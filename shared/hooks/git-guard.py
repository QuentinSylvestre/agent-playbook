#!/usr/bin/env python3
"""Refuse the git commands that `shared/AGENTS.md § Commit Safety` and `§ Git Staging` ban.

A pre-tool hook, run by each client before a shell command. It reads the client's JSON on stdin, finds the
git commands in the shell command it carries, and exits 2 with the reason on stderr when one is banned.
Every other outcome exits 0 with no output.

Refused:
  git reset               every form, except `git reset --hard <sha>` in a linked worktree on a research/*
                          branch (shared/skills/qauto-research/SKILL.md § Git Exception)
  git commit --amend      and what commits every change: `git commit -a`, `git commit .`
  git revert
  git add                 with -A, -u, `.` or another whole-tree path; a named path is allowed
  git stash               without a path, and `drop` / `clear`; list, show, pop, apply are allowed
  git restore, checkout   of the whole tree, `checkout -f` without `-- <path>`, and `switch -f`; a named path
                          is allowed, because an agent may discard its own edits
  --autostash             on pull, rebase and merge
A --help or --dry-run form is allowed.

It stops habit, not intent: it reads the command text, so an alias, a script file or a command built at run
time passes. It therefore fails open. A payload it cannot read, a shell syntax it cannot split or an error of
its own lets the call through, because a guard on every shell command that failed closed would stop all work.

Run by hand: git-guard.py --selftest
"""
import json
import os
import re
import subprocess
import sys

POSIX_SHELLS = {"bash", "sh", "zsh", "dash"}
# Words that may stand before a command, with the options of each that take a value.
WRAPPERS = {"sudo": ("-u", "-g", "-h", "-p", "-C"), "env": ("-u", "-C"), "xargs": ("-n", "-I", "-P", "-L", "-d", "-s", "-a"),
            "nice": ("-n",), "timeout": ("-k", "-s"), "command": (), "time": (), "nohup": (), "exec": (), "then": (),
            "do": (), "else": (), "if": (), "while": (), "until": (), "!": (), "&": ()}
ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
HERE_STRING_RE = re.compile(r"@(['\"])[ \t]*\r?\n.*?\r?\n\1@", re.S)
HEREDOC_RE = re.compile(r"<<-?[ \t]*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\?([^\s'\"\\;&|<>()]+))")
BRACE_WORD_RE = re.compile(r"\{[^\s{}]*\}")
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
AUTOSTASH_RE = re.compile(r"^(rebase|merge)\.autostash=(true|1|yes|on)$", re.I)
WHOLE_TREE = {".", "..", "*", ":", ":/", ":/.", ":/*", "./*", ":(top)", "$PWD", "${PWD}"}
STASH_ACTIONS = {"list", "show", "pop", "apply", "branch", "create", "store", "drop", "clear", "save", "push", "export", "import"}
SHA_RE = re.compile(r"^([0-9a-fA-F]{7,64}|\$\{?\w+\}?)$")  # or a variable holding one
# Per git command: one-letter options whose value may be the next word, those whose value is only ever
# attached, and long options whose value is the next word.
VALUES = {
    "commit": ("mFCct", "Su", {"--message", "--file", "--author", "--date", "--template", "--reuse-message",
                               "--reedit-message", "--fixup", "--squash", "--cleanup", "--trailer"}),
    "checkout": ("bB", "", {"--orphan", "--conflict"}),
    "switch": ("cC", "", {"--create", "--force-create", "--orphan", "--conflict"}),
    "restore": ("s", "U", {"--source", "--conflict"}),
    "stash": ("m", "", {"--message"}),
}


class Splitter:
    """Splits a shell command into simple commands, each a list of words. Quoted text stays in its word;
    redirections, comments and heredoc bodies are dropped, because none of them names a git argument."""

    def __init__(self, text):
        self.text = HERE_STRING_RE.sub("''", text)
        self.found, self.heredocs = [], []

    def skip_heredocs(self, i):
        """From just after a newline -> just after the last waiting heredoc body."""
        while self.heredocs and i < len(self.text):
            end = self.text.find("\n", i)
            end = len(self.text) if end < 0 else end
            if self.text[i:end].strip() == self.heredocs[0]:
                self.heredocs.pop(0)
            i = end + 1
        return i

    def double_quoted(self, i):
        """From just after the opening quote -> (text, index after the closing quote)."""
        text, out = self.text, ""
        while i < len(text) and text[i] != '"':
            if text[i] in "\\`" and text[i + 1:i + 2] in ('"', "\\", "$", "`"):
                out += text[i + 1]
                i += 2
            elif text.startswith("$(", i):
                i = self.scan(i + 2, True)
                out += "$()"
            else:
                out += text[i]
                i += 1
        return out, i + 1

    def scan(self, i=0, nested=False):
        """Read commands from i to the end, or to the `)` that closes a `$(`. -> the index after it."""
        text, words, word, depth, skip = self.text, [], None, 0, False

        def end_word():
            nonlocal word, skip
            if word is not None:
                if not skip:
                    words.append(word)
                skip = False
            word = None

        def end_command():
            nonlocal words, skip
            end_word()
            skip = False
            if words:
                self.found.append(words)
            words = []

        while i < len(text):
            ch, nxt = text[i], text[i + 1:i + 2]
            if ch == '"':
                part, i = self.double_quoted(i + 1)
                word = (word or "") + part
                continue
            if ch == "'":
                end = text.find("'", i + 1)
                end = len(text) if end < 0 else end
                word = (word or "") + text[i + 1:end]
                i = end + 1
                continue
            if ch == "$" and nxt == "'":  # $'...' takes backslash escapes
                match = re.compile(r"(?:[^'\\]|\\.)*", re.S).match(text, i + 2)
                word = (word or "") + match.group(0)
                i = match.end() + 1
                continue
            if ch == "$" and nxt == "(":
                word = (word or "") + "$()"
                i = self.scan(i + 2, True)
                continue
            if ch in "\\`" and nxt in ("\n", "\r") and nxt:  # a continued line, in bash or PowerShell
                i += 3 if text.startswith("\r\n", i + 1) else 2
                continue
            if ch == "\\" and nxt in (" ", "'", '"', "\\", "$") and nxt:
                word = (word or "") + nxt
                i += 2
                continue
            if text.startswith("<#", i):  # a PowerShell comment
                end = text.find("#>", i)
                i = len(text) if end < 0 else end + 2
                continue
            if ch == "#" and word is None:
                end = text.find("\n", i)
                i = len(text) if end < 0 else end
                continue
            if text.startswith("<<", i) and text[i + 2:i + 3] != "<":
                match = HEREDOC_RE.match(text, i)
                if match:
                    if word and word.isdigit():
                        word = None
                    end_word()
                    self.heredocs.append(next(g for g in match.groups() if g))
                    i = match.end()
                    continue
            if ch in "<>" or (ch == "&" and nxt == ">"):
                if word is not None and (word.isdigit() or word == "*"):  # 2> or PowerShell's *>
                    word = None
                end_word()
                while i < len(text) and text[i] in "<>&|":
                    i += 1
                skip = text[i:i + 1] != "("  # the next word is the target, unless this is <( or >(
                continue
            if ch in "{}" and (BRACE_WORD_RE.match(text, i) or (word and "{" in word)):
                match = BRACE_WORD_RE.match(text, i)  # {a,b}.py or stash@{0}, not a block
                word = (word or "") + (match.group(0) if match else ch)
                i = match.end() if match else i + 1
                continue
            if ch in " \t\r":
                end_word()
            elif ch in "\n;|&(){}`":
                end_command()
                if ch == "\n":
                    i = self.skip_heredocs(i + 1)
                    continue
                depth += {"(": 1, ")": -1}.get(ch, 0)
                if nested and depth < 0:
                    return i + 1
            else:
                word = (word or "") + ch
            i += 1
        end_command()
        return i


def program(word):
    name = re.split(r"[\\/]", word)[-1].lower()
    return name[:-4] if name.endswith(".exe") else name


def unwrap(words):
    """Drop variable assignments and wrappers such as sudo or timeout from the front of a command."""
    while words:
        name = program(words[0])
        if ASSIGN_RE.match(words[0]):
            words = words[1:]
        elif name in WRAPPERS:
            words = words[1:]
            while words and words[0].startswith("-"):
                words = words[2 if words[0] in WRAPPERS[name] else 1:]
            if name == "timeout":
                words = words[1:]
        else:
            break
    return words


def resolve(folder, path):
    path = re.sub(r"^(\$HOME|\$\{HOME\}|\$env:USERPROFILE|~)(?=$|[\\/])", lambda m: os.path.expanduser("~"), path, flags=re.I)
    if os.name == "nt":
        path = re.sub(r"^/([A-Za-z])(?=$|/)", r"\1:", path)  # Git Bash's /c/ is C:/
    return os.path.join(folder, path)


def parse_options(verb, args):
    """-> (options: long names and one-letter options such as "-a", words before `--`, words after it)."""
    separate, attached, long_values = VALUES.get(verb, ("", "", set()))
    options, words, i = set(), [], 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            return options, words, args[i + 1:]
        if arg.startswith("--"):
            options.add(arg.split("=")[0])
            i += arg in long_values
        elif re.match(r"^-[A-Za-z]", arg):
            for k, ch in enumerate(arg[1:], 1):
                options.add("-" + ch)
                if ch in separate:
                    i += k == len(arg) - 1
                    break
                if ch in attached:
                    break
        else:
            words.append(arg)
        i += 1
    return options, words, []


def whole_tree(paths):
    return any(p in WHOLE_TREE or p.replace("\\", "/").rstrip("/") in WHOLE_TREE for p in paths)


def in_research_worktree(folder):
    """True in a linked worktree whose branch is research/*."""
    try:
        done = subprocess.run(["git", "-C", folder, "rev-parse", "--path-format=absolute", "--git-dir",
                               "--git-common-dir", "--abbrev-ref", "HEAD"],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    lines = done.stdout.decode("utf-8", "replace").splitlines()
    return done.returncode == 0 and len(lines) == 3 and lines[0] != lines[1] and lines[2].startswith("research/")


def git_problem(args, folder):
    """The reason to refuse one git command, given the words after `git`, or None."""
    i, autostash = 0, False
    while i < len(args) and args[i].startswith("-"):
        if args[i] in GIT_VALUE_OPTIONS:
            value = args[i + 1] if i + 1 < len(args) else ""
            if args[i] == "-C":
                folder = resolve(folder, value)
            autostash = autostash or bool(args[i] == "-c" and AUTOSTASH_RE.match(value))
            i += 1
        i += 1
    if i >= len(args):
        return None
    verb = "add" if args[i] == "stage" else args[i]
    options, words, paths = parse_options(verb, args[i + 1:])
    named = words + paths
    if options & {"--help", "-h"} or ("--dry-run" in options) or (verb == "add" and "-n" in options):
        return None
    if verb == "reset":
        if "--hard" in options and options <= {"--hard", "-q", "--quiet"} and len(named) == 1 \
                and SHA_RE.match(named[0]) and in_research_worktree(folder):
            return None
        return ("`git reset` can discard or unstage work of another agent or the user. Leave the index alone and "
                "commit your own files by path: git commit -m \"<msg>\" -- <your-files>")
    if verb == "revert":
        return "`git revert` is the user's decision. Explain what needs undoing and let them choose."
    if verb == "commit":
        if "--amend" in options:
            return "`git commit --amend` rewrites a commit that may not be yours. Make a new commit instead."
        if options & {"-a", "--all"} or whole_tree(named):
            return ("This commits every change, including other sessions' work. Commit your own files by path: "
                    "git commit -m \"<msg>\" -- <your-files>")
    if verb == "add":
        everything = options & {"-A", "--all", "-u", "--update", "--no-ignore-removal"}
        if whole_tree(named) or (everything and not named and "--pathspec-from-file" not in options):
            return "This stages every change, including other sessions' work. Stage your own files by path."
    if verb == "stash":
        action = words[0] if words and words[0] in STASH_ACTIONS else "push"
        if action in ("drop", "clear"):
            return "`git stash %s` deletes stashed work for good. Ask the user." % action
        named = [w for w in words if w != "push"] + paths
        scoped = named and not whole_tree(named) or "--pathspec-from-file" in options
        if action == "save" or (action == "push" and not scoped):
            return ("`git stash` takes every session's uncommitted work. For a clean baseline, use a separate folder: "
                    "git worktree add --detach <scratch-folder> HEAD")
    if verb in ("restore", "checkout", "switch"):
        force = options & {"-f", "--force", "--discard-changes"} and not (verb == "checkout" and paths) and verb != "restore"
        if force or (verb != "switch" and whole_tree(named)):
            return ("This discards every uncommitted change in the tree, including other sessions' work. Name only "
                    "files you changed yourself, after `--`.")
    if verb in ("pull", "rebase", "merge") and (autostash or "--autostash" in options):
        return "`--autostash` stashes every session's uncommitted work. Ask the user how to handle the open changes."
    return None


def inner_command(name, args):
    """The command text a shell program is given to run, or None."""
    for i, arg in enumerate(args):
        rest = args[i + 1:]
        if name in POSIX_SHELLS:
            if re.match(r"^-[a-z]*c$", arg):
                return rest[0] if rest else None
        elif name == "cmd":
            if arg.lower() in ("/c", "/k"):
                return " ".join(rest)
        elif re.match(r"^[-/]c", arg, re.I) and "command".startswith(arg[1:].lower()):
            return " ".join(rest)
        elif name == "powershell" and not arg.startswith("-") and (i == 0 or not re.match(r"^-(ex|ep|f|w|v|o|i|en|ps|co)", args[i - 1], re.I)):
            return " ".join(args[i:])  # Windows PowerShell runs a bare argument as a command
    return None


def find_problem(command, folder, depth=0):
    """The reason to refuse a shell command, given as text or as a list of words, or None."""
    if isinstance(command, str):
        splitter = Splitter(command)
        splitter.scan()
        found = splitter.found
    else:
        found = [command]
    for words in found:
        words = unwrap(words)
        if not words:
            continue
        name, args = program(words[0]), words[1:]
        problem = None
        if name in ("cd", "set-location", "pushd") and args:
            folder = resolve(folder, args[-1])
        elif name == "git":
            problem = git_problem(args, folder)
        elif (name in POSIX_SHELLS or name in ("pwsh", "powershell", "cmd")) and depth < 3:
            inner = inner_command(name, args)
            problem = inner and find_problem(inner, folder, depth + 1)
        if problem:
            return problem
    return None


def refusal(raw):
    """The reason to refuse the tool call in a hook payload, or None. Raises on a payload it cannot read."""
    data = json.loads(raw.decode("utf-8-sig"))
    tool_input = data.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if isinstance(command, list) and all(isinstance(word, str) for word in command):
        text = " ".join(command)
    elif isinstance(command, str):
        text = command
    else:
        return None
    if "git" not in text.lower():
        return None
    folder = data.get("cwd")
    return find_problem(command, folder if isinstance(folder, str) and folder else os.getcwd())


def main():
    try:
        problem = refusal(sys.stdin.buffer.read())
    except Exception:  # fail open: see the module docstring
        return 0
    if not problem:
        return 0
    text = "Refused by the playbook's git guard: %s\nIf the user wants this exact command, give it to them to run.\n" % problem
    sys.stderr.buffer.write(text.encode("utf-8"))
    return 2


# --- selftest ---------------------------------------------------------------

REFUSED = [
    "git reset", "git reset --hard abc1234", "git -C /x reset HEAD -- a", "git -c a.b=c --no-pager reset",
    "cd /tmp && git add -A", "git add .", "git add -u", "git add -Av", "git add ./", "git add --all", "git add -- .",
    "git commit -am 'x'", "git commit --all -m x", "git commit --amend --no-edit", "GIT_EDITOR=true git revert HEAD",
    "git stash", "git stash -u", "git stash push -m 'x y'", "git stash save x", "git stash drop", "git stash clear",
    "git restore .", "git restore --staged :/", "git checkout -- .", "git checkout -f", "git pull --rebase --autostash",
    'bash -lc "git status; git reset --hard"', "powershell.exe -NoProfile -Command git add -A",
    '"C:\\Program Files\\Git\\cmd\\git.exe" add -A', '& "C:/x/git.exe" stash', "if true; then git add .; fi",
    "$(git reset)", "git status\ngit reset", "git add \\\n  -A", "git add `\r\n  -A",
    "git commit -F - -- a <<'EOF'\nmessage\nEOF\ngit reset", "git add -A 2>&1", "git add -A > /dev/null",
    "git add -u >/dev/null 2>&1", "git stash 2>&1", "git stash &> log", "git add -A 1>$null", "git stash *> $null",
    "git commit -m 'a << b' -- a\ngit add -A", "cat <<< x\ngit add -A", "cat <<EOF-1\nx\nEOF-1\ngit add -A",
    "git commit -m x -- .", "git commit -m x .", "git add ..", "git add ./*", "git add :/*", "git stage -A",
    "git switch -f main", "git switch --discard-changes main", "git -c rebase.autoStash=true pull --rebase",
    "timeout 10 git reset --hard", "ls | xargs git add -A", "sudo -u bob git reset", "env -i A=b git reset",
    'powershell "git reset"', 'powershell -Exec Bypass -Command "git reset"', 'echo "$(git stash)"',
    "git checkout -f a.py", "(cd x; git stash)", "ForEach-Object { git stash }", "git log | cat; git add .",
]
ALLOWED = [
    "git add a.py b.py", "git add -A src/x", "git add -- .github/x", "git add -p a", "git status # git reset",
    "git commit -m 'never git reset; git add .' -- a", 'git commit -m "git add -A" -- a', "git commit -F msg -- a",
    "git commit -m all -- a", "git stash list", "git stash show -p", "git stash pop", "git stash push -m pre -- f.txt",
    "git checkout main", "git checkout -b x", "git checkout -- a.py", "git restore --staged -- a.py", "git switch x",
    "echo git reset", "grep -n 'git reset' f", "git log --grep='git revert'", "git rebase --onto a b", "git show HEAD:a",
    "git commit -F - -- a <<'EOF'\ngit reset\ngit add .\nEOF",
    "git commit -m \"$(cat <<'EOF'\nIt's a git reset\n\"git add .\"\nEOF\n)\" -- a",
    "git commit -m @'\nit's\ngit reset\n'@ -- a", "git", "", "'unclosed git reset",
    'echo "count: $(grep -cE "git add|git reset|git stash" f)"', 'X="$(rg -l "git stash|git reset" .)"; echo $X',
    "cat <<\\EOF\ngit reset\nEOF", "cat <<'END-OF-FILE'\ngit reset\nEND-OF-FILE", "cat <<'E O F' > f\ngit reset\nE O F",
    "git commit -uall -m x -- a", "git commit -Sabc -m x -- a", 'git commit -m "-a" -- a', "git commit -m --amend -- a",
    'git commit -m"all of it" -- a', "git commit --author '-a' -m x -- a", "git checkout -bfix/a", "git checkout -f -- a.py",
    "git reset --help", "git add --dry-run -A", "git add -n .", "git stash push -- {a,b}.py", "git stash show stash@{0}",
    "<# git reset #> git status", "echo $'don\\'t; git stash; x'", "git add a.py > /dev/null 2>&1", "diff <(git show a) <(git show b)",
    "gh pr create --title t --body \"$(cat <<'EOF'\n- don't use `git reset`; git add .\nEOF\n)\"", "git add src/. docs/x",
    "git ls-files | xargs -n 1 git add --", "git diff HEAD --stat | tail -1 && git push -u origin b 2>&1 | tail",
]


def selftest():
    import tempfile
    from unittest.mock import patch
    failed = []

    def check(ok, label):
        if not ok:
            failed.append(label)

    def run(payload):
        done = subprocess.run([sys.executable, "-I", os.path.abspath(__file__)], input=payload,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return done.returncode, done.stdout, done.stderr

    for command in REFUSED:
        check(find_problem(command, "."), "not refused: %r" % command)
    for command in ALLOWED:
        check(not find_problem(command, "."), "refused: %r" % command)
    payload = {"tool_name": "Bash", "cwd": ".", "tool_input": {"command": "git reset --hard"}}
    code, out, err = run(json.dumps(payload).encode("utf-8"))
    check(code == 2 and not out and b"git guard" in err, "a refusal exits 2 with a reason on stderr")
    code, _, _ = run(b"\xef\xbb\xbf" + json.dumps(payload).encode("utf-8"))
    check(code == 2, "a payload with a BOM is read")
    payload["tool_input"]["command"] = ["bash", "-lc", "git reset --hard"]
    check(run(json.dumps(payload).encode("utf-8"))[0] == 2, "a command given as a list is read")
    payload["tool_input"]["command"] = ["bash", "-lc", "git commit -m 'docs; git reset; x' -- a"]
    check(run(json.dumps(payload).encode("utf-8"))[0] == 0, "a list command keeps its quotes")
    for raw in (b"", b"{", b"[]", b"{}", b'{"tool_input": {"path": "git reset"}}', b"\xff\xfe"):
        check(run(raw) == (0, b"", b""), "an unreadable or unrelated payload passes in silence: %r" % raw)

    with tempfile.TemporaryDirectory(prefix="gg-") as tmp:
        main_tree, linked = os.path.join(tmp, "main"), os.path.join(tmp, "linked")

        def git(*args):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                            "-C", main_tree] + list(args), check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        os.mkdir(main_tree)
        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "x")
        git("worktree", "add", "-q", "-b", "research/x", linked)
        reset = "git reset --hard abc1234"
        check(not find_problem(reset, linked), "the research worktree may reset to a commit")
        check(not find_problem('cd "%s" && %s' % (linked, reset), tmp), "a cd into the research worktree is followed")
        for form in ("git reset -q --hard abc1234 2>&1", 'git reset --hard "$GOOD"', 'git -C "%s" reset --hard abc1234' % linked):
            check(not find_problem(form, linked), "the research worktree may run: %s" % form)
        # Restoring os.environ wholesale drops empty Git settings on Windows.
        # Home expansion only needs a temporary Python mapping.
        home = dict(os.environ, HOME=tmp, USERPROFILE=tmp)
        with patch.object(os, "environ", home):
            for form in ("cd ~/linked && ", "cd $HOME/linked >/dev/null && "):
                check(not find_problem(form + reset, "/"), "a home path is expanded: %s" % form)
            check(find_problem("cd ~/main && " + reset, "/"), "a home path outside the worktree stays protected")
        check(find_problem("git reset --hard", linked), "the research worktree may not reset without a commit")
        check(find_problem("git add -A", linked), "every other rule holds in the research worktree")
        check(find_problem(reset, main_tree), "the main tree may not reset")
        git("checkout", "-q", "-b", "research/y")
        check(find_problem(reset, main_tree), "a research branch in the main tree may not reset")
        git("worktree", "remove", linked)
    for label in failed:
        print("FAIL %s" % label)
    print("git-guard selftest: %d failure(s)" % len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(selftest() if sys.argv[1:] == ["--selftest"] else main())
