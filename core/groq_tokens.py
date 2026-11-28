"""Offline GPT-OSS tokenizer; never downloads anything at application runtime."""
from functools import lru_cache
from pathlib import Path
import json
import tomllib


@lru_cache(maxsize=1)
def encoder():
    import tiktoken
    from tiktoken.load import load_tiktoken_bpe
    root=Path(__file__).resolve().parents[1]/'prompts/tokenizers'
    cfg=tomllib.loads((root/'o200k_harmony.toml').read_text(encoding='utf-8'))
    return tiktoken.Encoding(name=cfg['name'],pat_str=cfg['pat_str'],
        mergeable_ranks=load_tiktoken_bpe(str(root/'o200k_base.tiktoken'),expected_hash=cfg['sha256']),
        special_tokens=cfg['special_tokens'])


def request_bound(request):
    if request.get('model') not in ('openai/gpt-oss-120b','openai/gpt-oss-20b'):
        raise ValueError('QA14_TOKENIZER_UNSUPPORTED_MODEL')
    # The model receives parsed message strings, not the outer HTTP JSON's
    # escaped representation. Include the schema and conservative chat framing.
    texts=[m['content'] for m in request['messages']]
    texts.append(json.dumps(request.get('response_format',{}),ensure_ascii=False,separators=(',',':')))
    return sum(len(encoder().encode_ordinary(t)) for t in texts)+256+request['max_completion_tokens']
