"""Local Streamlit entry with a Windows selector loop for reliable TCP accept."""
import asyncio
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def main(arguments=None):
    arguments = list(sys.argv[1:] if arguments is None else arguments)
    previous_policy = asyncio.get_event_loop_policy()
    previous_argv = sys.argv[:]
    try:
        if sys.platform == 'win32':
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        from streamlit.web import cli
        sys.argv = ['streamlit', 'run', str(ROOT / 'app.py'), *arguments]
        return cli.main()
    finally:
        sys.argv = previous_argv
        asyncio.set_event_loop_policy(previous_policy)


if __name__ == '__main__':
    main()
