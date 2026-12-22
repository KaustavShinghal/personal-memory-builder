"""Route queries over one physically screened combined archive."""
import re

CODEX_REQUEST = re.compile(r'\b(?:in|from|across|through|using)\s+(?:(?:our|the|my|your)\s+)?'
                           r'(?:(?:recent|local|saved|archived)\s+)?codex\s+(?:chats?|history|work|sessions?|logs|records)|'
                           r'\bcodex[- ]only\b', re.I)
CHATGPT_REQUEST = re.compile(r'\b(?:chatgpt\s+(?:export|archive|chat history)|original\s+(?:chatgpt\s+)?export)\b', re.I)
BOTH_REQUEST = re.compile(r'\b(?:both|alongside|and)\b.{0,90}\bcodex\s+(?:chats?|history|work|sessions?|logs|records)', re.I)


def source_scope(task):
    if task.source != 'auto':
        return task.source
    codex = bool(CODEX_REQUEST.search(task.text))
    chatgpt = bool(CHATGPT_REQUEST.search(task.text))
    claude = re.search(r'\bclaude(?: desktop| code)?[- ](?:only|chats?|conversations?|export|history|sessions?)\b',
                       task.text,re.I)
    if claude:
        return 'all' if re.search(r'\b(?:codex|chatgpt|langflow)\b',task.text,re.I) else 'claude'
    if chatgpt and (codex or BOTH_REQUEST.search(task.text)):
        return 'all'
    if codex:
        return 'codex'
    if chatgpt:
        return 'chatgpt'
    return 'auto'
