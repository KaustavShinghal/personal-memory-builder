"""Generic cues only. Match provisionally, verify the actual source and scope."""
REQUIREMENTS = (
    (r'\b(?:limits?|budget|cost|spend)\b', 'Spending constraint',
     ('at most', 'limit', 'budget', 'up to', 'no more than'), r'\b(?:at most|limit|budget|up to|no more than)\b'),
    (r'\b(?:scope|approval|permission|authorize|allowed|before|proceed)\b', 'Permission and sequence',
     ('before', 'unless', 'only if', 'do not', 'wait for', 'approval'), r'\b(?:before|unless|only if|do not|wait for|approval)\b'),
    (r'\b(?:measured|metrics?|denominator|counts?|rate)\b', 'Measurement criteria',
     ('included', 'excluded', 'total', 'measured', 'counted'), r'\b(?:included|excluded|total|measured|counted)\b'),
)
