"""#2594: דגלי השורה עברו מ-server/main.py ל-server/cli_args.py, בלי שינוי התנהגות."""
import server.main
from server import cli_args


def test_main_keeps_build_parser_for_the_callers_that_read_it_there():
    assert server.main.build_parser is cli_args.build_parser


def test_the_parser_still_defaults_to_an_empty_server_url_and_takes_the_flags():
    args = cli_args.build_parser().parse_args([])
    assert args.server_url == ""
    args = cli_args.build_parser().parse_args(["--server-url", "https://10.44.12.10:7712"])
    assert args.server_url == "https://10.44.12.10:7712"
