import argparse
import asyncio
import sys

from . import __version__
from .adapter import public_endpoint, serve


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Bridge a self-hosted reader over stdio. For the hosted account service, register https://www.picklerick.ai/mcp/account directly in an OAuth-capable MCP client."
    )
    parser.add_argument(
        "--url",
        required=True,
        help="Explicit upstream URL for a self-hosted catalog that permits public reads",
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
