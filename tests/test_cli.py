from humanagain.cli import main


def test_help_lists_commands(capsys):
    assert main(["--help"]) == 0
    out = capsys.readouterr().out
    assert "rewrite" in out and "analyze" in out


def test_stub_commands_return_2(capsys):
    assert main(["analyze", "--profile", "x"]) == 2
    assert "not implemented" in capsys.readouterr().err
