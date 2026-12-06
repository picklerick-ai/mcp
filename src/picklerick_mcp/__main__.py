import argparse
import asyncio
import sys

from . import __version__
from .adapter import PUBLIC_MCP, public_endpoint, serve


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Connect a stdio MCP host to the PickleRick public catalog."
    )
    parser.add_argument(
        "--url",
        default=PUBLIC_MCP,
        help="Public upstream MCP URL (default: %(default)s)",
    )
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args()
    try:
        public_endpoint(args.url)
    except ValueError as exc:
        parser.error(str(exc))
    try:
        asyncio.run(serve(args.url))
    except KeyboardInterrupt:
        pass
    except Exception:
        print(
            "The MCP reader could not complete its connection. Check the upstream URL and network.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
