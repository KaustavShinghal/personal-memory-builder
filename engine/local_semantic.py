"""Optional CPU search over the verified release. No remote encoders or shared caches."""

import hashlib
from io import BytesIO
import json
from pathlib import Path
import tempfile
from time import monotonic

from memory import spans
from screening import clean

INPUT_LIMIT = 224
CHUNK_CHARS = 880
DIMENSIONS = 384
QUERY_PREFIX = 'Represent this sentence for searching relevant passages: '
# The legacy filename covers both speakers in this format.
INDEX_FILENAME = 'user-excerpts.npz'
ASSETS = ('model_int8.onnx', 'tokenizer.json')
FORMAT = 'screened-turns-v2'


def encoder(model_bytes, tokenizer_bytes):
    import onnxruntime
    from tokenizers import Tokenizer

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    session = onnxruntime.InferenceSession(model_bytes, options, providers=['CPUExecutionProvider'])
    tokenizer = Tokenizer.from_str(tokenizer_bytes.decode('utf-8'))
    tokenizer.enable_padding()
    tokenizer.enable_truncation(max_length=INPUT_LIMIT)
    return session, tokenizer


def encode(texts, runtime):
    import numpy as np

    session, tokenizer = runtime
    tokens = tokenizer.encode_batch(texts)
    values = {'input_ids': [row.ids for row in tokens], 'attention_mask': [row.attention_mask for row in tokens],
              'token_type_ids': [row.type_ids for row in tokens]}
    vectors = session.run(None, {item.name: np.asarray(values[item.name], dtype=np.int64)
                                 for item in session.get_inputs()})[0][:, 0, :]
    if vectors.shape != (len(texts), DIMENSIONS) or not np.isfinite(vectors).all():
        raise ValueError('Expected finite 384-dimensional CLS vectors.')
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if (norms < 1e-12).any() or not np.isfinite(norms).all():
        raise ValueError('Invalid embedding norm.')
    return vectors / norms


def directory_for(db):
    return Path(db.execute('PRAGMA database_list').fetchone()[2]).parent / 'local-semantic'


def archive_signature(db):
    owner = db.execute("SELECT value FROM builder_meta WHERE key='owner'").fetchone()[0]
    archive = db.execute('SELECT signature FROM archives').fetchone()[0]
    return hashlib.sha256(json.dumps([FORMAT, owner, archive]).encode()).hexdigest()


def documents(db):
    rows = db.execute("""SELECT m.rowid,m.role,m.text FROM messages m JOIN chats c ON c.id=m.chat_id
                         WHERE c.private=0 AND m.role IN ('user','assistant') AND m.branch_position IS NOT NULL
                         ORDER BY m.rowid""")
    for rowid, role, text in rows:
        for start, end in spans(text, size=CHUNK_CHARS):
            yield (rowid, start, end), role, text[start:end]


def hashes(assets):
    return {name: hashlib.sha256(data).hexdigest() for name, data in assets.items()}


def build(db, directory):
    """The caller has already matched both provided assets to the approved plan."""
    import numpy as np

    started = monotonic()
    signature = archive_signature(db)
    assets = {name: (directory / name).read_bytes() for name in ASSETS}
    runtime = encoder(*assets.values())
    offsets, pieces, batch = [], [], []
    roles = dict(user=0, assistant=0)
    for location, role, text in documents(db):
        roles[role] += 1
        offsets.append(location)
        batch.append(clean(text))
        if len(batch) == 48:
            pieces.append(encode(batch, runtime).astype(np.float16))
            batch.clear()
    if batch:
        pieces.append(encode(batch, runtime).astype(np.float16))
    if not pieces or signature != archive_signature(db):
        raise ValueError('No eligible turns or archive changed.')
    with tempfile.NamedTemporaryFile(dir=directory, prefix='index-', suffix='.npz', delete=False) as stream:
        pending = Path(stream.name)
        np.savez(stream, vectors=np.concatenate(pieces), spans=np.asarray(offsets, dtype=np.int64),
                 signature=np.asarray(signature))
    pending.replace(directory / INDEX_FILENAME)
    assets[INDEX_FILENAME] = (directory / INDEX_FILENAME).read_bytes()
    meta = dict(format=FORMAT, archive=signature, sha256=hashes(assets), dimensions=DIMENSIONS,
                chunks=roles, seconds=round(monotonic() - started, 3), provider_calls=0,
                source='Owner-supplied local ONNX and tokenizer, CLS pooling on screened turns')
    db.execute("INSERT INTO builder_meta VALUES('local_semantic',?)", (json.dumps(meta),))
    return meta


def _load(db, directory):
    """Use the exact verified bytes, even if files change between calls."""
    import numpy as np

    def require(ok):
        if not ok:
            raise ValueError('Local semantic index verification failed. Rebuild the release.')

    record = db.execute("SELECT value FROM builder_meta WHERE key='local_semantic'").fetchone()
    require(record is not None)
    meta = json.loads(record[0])
    signature = archive_signature(db)
    require(meta.get('format') == FORMAT and meta.get('archive') == signature
            and meta.get('dimensions') == DIMENSIONS)
    assets = {n: (directory / n).read_bytes() for n in (*ASSETS, INDEX_FILENAME)}
    require(meta['sha256'] == hashes(assets))
    with np.load(BytesIO(assets.pop(INDEX_FILENAME)), allow_pickle=False) as data:
        require(data['signature'].item() == signature)
        vectors, offsets = data['vectors'].astype(np.float32), data['spans']
    require(offsets.dtype == np.int64 and offsets.ndim == 2 and offsets.shape[1] == 3
            and vectors.shape == (len(offsets), DIMENSIONS) and len(offsets)
            and np.allclose(np.linalg.norm(vectors, axis=1), 1., atol=.002))
    roles = dict(user=0, assistant=0)
    for index, (position, role, _) in enumerate(documents(db)):
        require(index < len(offsets) and tuple(offsets[index]) == position)
        roles[role] += 1
    require(roles == meta['chunks'] and sum(roles.values()) == len(offsets))
    return meta, vectors, offsets, encoder(*assets.values())


def verify(db, directory):
    """Verify a complete optional release before serving it."""
    try:
        meta, _, _, runtime = _load(db, directory)
        encode([QUERY_PREFIX + 'offline verification'], runtime)
    except Exception as exc:
        raise ValueError('Verify local index, matching ONNX runtime and tokenizer, or rebuild without a model.') from exc
    return meta


def retrieve(db, queries, window, *, role='', chat_id='', origin='', project_name='', limit=65):
    """Return ranked spans and an explicit availability reason. Filter before scoring."""
    from memory_inspection import history_filters
    if window.end is not None:
        return None, 'historical_cutoff'
    directory = directory_for(db)
    if not directory.is_dir():
        return None, 'no_local_index'
    try:
        import numpy as np
        _, vectors, offsets, runtime = _load(db, directory)
        parameters, _, eligible, _ = history_filters(window, role, chat_id, project_name, origin)
        ids = [row[0] for row in db.execute(
            'SELECT m.rowid FROM messages m JOIN chats c ON c.id=m.chat_id WHERE ' + eligible, parameters)]
        allowed = np.flatnonzero(np.isin(offsets[:, 0], ids))
        if not allowed.size:
            return [[] for _ in queries], None
        encoded = encode([QUERY_PREFIX + q for q in queries], runtime)
        ranked = []
        for scores in encoded @ vectors[allowed].T:
            order = np.argsort(-scores, kind='stable')[:limit]
            ranked.append([(*map(int, offsets[allowed[j]]), float(scores[j])) for j in order])
        return ranked, None
    except ImportError:
        return None, 'runtime_unavailable'
    except Exception:
        # Never surface paths or model diagnostics to the assistant. Release verification
        # remains mandatory at open and is deliberately outside this fallback.
        return None, 'index_or_encoder_unavailable'


def search(db, queries, cutoff, limit=65):
    """Compatibility path for user-only topic and decision readers."""
    from memory_inspection import Window
    window = Window()
    window.end = cutoff
    return retrieve(db, queries, window, role='user', limit=limit)[0]
