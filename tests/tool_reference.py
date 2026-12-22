"""Generate the per-tool human reference without opening an archive."""
from pathlib import Path
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import builder as b

# Illustrations are deliberately short. They describe shapes of results rather than model answers.
EXAMPLES={
    'get_task_context': ('A task brief points to the corrected cover and its proof requirement.', 'search_history', 'Ask for one distinguishing project if scope is missing.'),
    'get_memory_guide': ('A reader workflow explains citations and date limits.', 'get_archive_overview', 'List the server tools again if a name is unknown.'),
    'get_archive_overview': ('The demo has two eligible conversations.', 'list_projects', 'Confirm the source filter and snapshot before assuming absence.'),
    'list_projects': ('Harbor is an available project label.', 'find_conversations', 'Search words from the original message instead of guessing a project.'),
    'trace_advice': ('A recommendation is followed by an owner-reported failed trial.', 'investigate_outcome', 'Leave adoption unknown without owner evidence.'),
    'investigate_outcome': ('A test run and a later real attempt have different outcomes.', 'trace_advice', 'Ask what happened after the proposed test.'),
    'get_experience_history': ('An attempt has a dated observation and a separate lesson.', 'trace_decision', 'Check the originals before inferring a lesson.'),
    'get_development_profile': ('A working hypothesis has supporting and limiting examples.', 'get_working_profile', 'No reviewed theme means no warranted personal conclusion.'),
    'get_working_profile': ('A reviewed card suggests checking a physical proof.', 'get_development_profile', 'Look for a dated user request and avoid guessing preferences.'),
    'get_project_timeline': ('A project shows a choice followed by a correction.', 'trace_decision', 'Resolve the exact project label before retrying.'),
    'compare_projects': ('A signed proof is outstanding for one project only.', 'get_project_timeline', 'Search the missing side separately and keep scope unchanged.'),
    'explore_topic': ('Two different projects mention proofs.', 'search_history', 'Try a distinctive phrase from the owner.'),
    'trace_decision': ('An early choice and its replacement have different dates.', 'read_conversation', 'Report the last known position and what remains unresolved.'),
    'search_working_memory': ('A provisional decision links to an original statement.', 'search_history', 'Look in original messages even when no derived claim exists.'),
    'find_conversations': ('A matching title yields a chat ID.', 'search_history', 'Titles are incomplete. Search message bodies in the same scope.'),
    'search_history': ('A user passage mentions a signed proof with a node ID.', 'read_conversation', 'Check diagnostics, then try the owner’s wording within the same filters.'),
    'read_conversation': ('The turns surrounding a rehearsal show a subsequent failure.', 'get_source_message', 'Use a verified anchor and check skipped turns before deciding.'),
    'get_source_message': ('A dated owner message supplies the exact exception.', 'verify_sources', 'Withhold the claim if its source is absent or inaccessible.'),
    'verify_sources': ('Two cited nodes resolve with speaker and date.', 'get_source_message', 'Remove invalid citations. Never complete a partial ID from a guess.'),
    'review_decision': ('A draft conflicts with a prior condition.', 'get_task_context', 'Start a fresh brief using exactly the same task and scope.'),
    'get_coaching_evidence': ('A recurring concern has an exception in a different setting.', 'get_experience_history', 'Avoid generalizing from one example.'),
    'search_supporting_records': ('An approved test report points to its parent chat.', 'search_history', 'Seek the original owner report rather than inferring an outcome.'),
    'get_evidence_links': ('The correction links to the earlier choice.', 'read_conversation', 'Read the surrounding conversation if no relation was indexed.'),
}

def render():
    lines=['# Memory tool reference','',
           'Generated from the read-only server definitions. Run `python -I -B -X utf8 builder.py catalog` for complete machine-readable schemas, including nested types and bounds. Demo names are invented. Replace them with labels and source IDs returned by this installation. Names in angle brackets are placeholders. A tool can return an empty result when its optional evidence is absent.','',
           'Start with [the workflow](RETRIEVAL.md). The local server has no write operation. Track IDs only within their originating response.','']
    for n,t in b.mcp.TOOLS.items():
        lines+=['- ['+n+'](#'+n+')']
    for n,t in b.mcp.TOOLS.items():
        result,alternative,empty=EXAMPLES[n]
        lines+=['','## '+n,'',t.description,'','**Illustrative result.** '+result,
                '', '**If empty or restricted.** '+empty+' Never widen an approved scope to recover a missing result.',
                '', 'For a different view, see ['+alternative+'](#'+alternative+').',
                '','| Argument | Required | Type | Meaning |','|---|---|---|---|']
        for name,s in t.fields.items():
            kind=s['type']
            if 'enum' in s: kind+=' ('+', '.join(s['enum'])+')'
            if 'default' in s: kind+=', default '+json.dumps(s['default'])
            lines+=['| `'+name+'` | '+('Yes' if name in t.required else 'No')+' | '+kind+' | '+s.get('description','').replace('|','/')+' |']
        minimal={k:v for k,v in t.example.items() if k in t.required}
        b.mcp.validate(minimal,t.definition(n)['inputSchema'])
        lines+=['','Minimum arguments','','```json',json.dumps(minimal,ensure_ascii=False,indent=2),'```']
        if minimal!=t.example:
            lines+=['','Example with options','','```json',json.dumps(t.example,ensure_ascii=False,indent=2),'```']
    return '\n'.join(lines)+'\n'

if __name__=='__main__':
    target=b.HERE/'docs'/'TOOLS.md'
    if sys.argv[1:]==['--write']:
        target.write_text(render(),encoding='utf8')
    elif target.read_text(encoding='utf8')!=render():
        raise SystemExit('Reference changed. Review the catalog and regenerate with --write.')
    print('Documented read-only tools:',len(b.mcp.TOOLS))
