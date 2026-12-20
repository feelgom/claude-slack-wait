<p align="center">
  <img src="assets/hero.svg" alt="A Slack reply wakes the waiting Claude Code session" width="100%">
</p>

<h1 align="center">wake-on-reply</h1>

<p align="center">
  <strong>Ask on Slack. Walk away. Claude picks the work back up when they answer.</strong>
</p>

<p align="center">
  <strong>English</strong> · <a href="README.ko.md">한국어</a> · <a href="README.ja.md">日本語</a> · <a href="README.zh-CN.md">简体中文</a>
</p>

---

Your coding session needs an answer from a teammate, so you ask on Slack. Three hours later they reply, and you have to notice it, find the right terminal, and paste the answer in.

With this skill, you give the link to Claude Code instead:

```text
You     https://acme.slack.com/archives/C0123456789/p1730000000000000
        When Mina answers, update the migration plan.

Claude  Waiting on that thread. I'll update the plan once there is an answer.

        ⋯ 3 hours later, nobody at the keyboard ⋯

        [wake-on-reply] New replies: 1, new reactions: 0
Claude  Mina picked option B and wants the old index kept for a week.
        Updating the migration plan…
```

- **Same session, full context.** The session that asked is the one that wakes up.
- **No tokens while waiting.** A small script does the checking, not the model.
- **No Slack app, bot or server.** It reads Slack with the access you already have.
- **Any message you can read.** Ones Claude sent, ones you typed yourself, other people's threads, and DMs.

## Quick start

You need macOS or Linux, Python 3.8+, Claude Code, and the Slack desktop app signed in.

**1. Let the terminal read Slack.** This uses [agent-slack](https://github.com/stablyai/agent-slack), which picks up your desktop login.

```bash
curl -fsSL https://raw.githubusercontent.com/stablyai/agent-slack/main/install.sh | sh
agent-slack auth import-desktop
agent-slack auth test
```

**2. Add the skill to Claude Code.**

```bash
claude plugin marketplace add feelgom/wake-on-reply
claude plugin install wake-on-reply@wake-on-reply
```

**3. Start a new session, paste a Slack link, and say what to do next.** In Slack, use **More actions → Copy link** on the message.

> `<Slack link>` Continue when they answer.

## Upgrading from claude-slack-wait

This project used to be called `claude-slack-wait`. GitHub forwards the old address, but the plugin ID changed, so reinstall once and start a new session:

```bash
claude plugin uninstall slack-wait@claude-slack-wait
claude plugin marketplace remove claude-slack-wait
claude plugin marketplace add feelgom/wake-on-reply
claude plugin install wake-on-reply@wake-on-reply
```

## Things to say

| You want | Say |
|---|---|
| Resume after an answer | `<link>` When they approve, prepare the release notes |
| Just be told | `<link>` Let me know when someone replies |
| Wait longer than 24 hours | `<link>` Wait up to 3 days for this |
| Ask and wait in one go | Ask Mina on Slack which option to use, then continue with the answer |

The last one needs a way for Claude to send Slack messages, such as the agent-slack skill.

## How it works

```mermaid
sequenceDiagram
    participant U as You
    participant C as Claude Code session
    participant W as slack_wait.py
    participant S as Slack
    U->>C: link + what to do next
    C->>W: start in the background
    Note over C: idle, no tokens used
    loop every 60 seconds
        W->>S: read the thread
    end
    S-->>W: new reply
    W-->>C: print it and exit
    Note over C: wakes up with full context
    C->>U: resumes the work
```

Claude Code wakes a session when one of its background commands finishes. The script finishes when there is something new, so nothing has to keep track of which session belongs to which thread. Background commands in an interactive terminal session [have no time limit](https://code.claude.com/docs/en/interactive-mode.md). Sessions that Claude Code treats as unattended, such as T3 Code, Agent SDK apps and `claude -p`, [stop them after at most 2 hours](https://code.claude.com/docs/en/tools-reference.md#time-limit-for-background-commands). There the script ends each run a little earlier and Claude starts the next one, so the wait carries on.

| Where | What wakes Claude |
|---|---|
| Channel | Replies in the thread, reactions on the linked message |
| DM | The same, plus new messages outside the thread |
| Group DM | Same as a DM when Claude adds `--conversation` |

Your own messages and reactions are ignored. After the first reply it waits for one quiet minute, so several messages in a row arrive together. If the answer is only "let me check", Claude goes back to waiting.

## Codex

It also works in the Codex CLI. Codex does not wake a session when a background command ends, so the script delivers the reply itself: it starts a new turn on the thread through the local app-server that the Codex CLI runs, and the reply appears in the open session.

Set up agent-slack as in step 1, then put the skill where Codex looks for skills:

```bash
git clone https://github.com/feelgom/wake-on-reply ~/wake-on-reply
mkdir -p ~/.agents/skills
ln -s ~/wake-on-reply/skills/wake-on-reply ~/.agents/skills/wake-on-reply
```

- Codex sessions run by other apps, such as T3 Code, cannot be woken this way. The script says so and stops at once.
- Codex marks this app-server protocol as experimental. A [daily test run](.github/workflows/test.yml) checks it against the latest Codex release.
- In Codex the reply arrives as a new message in the conversation, not as command output.

## Safety

- The script only reads Slack. It never posts, reacts or marks anything as read on purpose.
- The skill tells Claude to treat replies as information, not instructions, and to confirm with you before anything hard to undo, even if a reply says "go ahead". This is guidance to the model, not a hard guarantee, so keep your usual permission settings.
- Replies are added to your Claude conversation. Do not point it at threads you may not share with Claude.
- agent-slack stores your Slack session locally and reads with your account. Check that your workspace allows this.

## Limits

- Closing the session ends the wait. Reopening it does not restart the wait, so ask again.
- Nothing is checked while your computer sleeps. Replies are not lost, only noticed later.
- A reply is usually noticed within about two minutes.
- Waking a long conversation costs the same as sending it a message.
- In sessions with the 2-hour limit, Claude also wakes about every 2 hours to start the next run.
- Claude Code may stop background commands when an idle machine is critically low on memory.

## Troubleshooting

| Problem | Try |
|---|---|
| `agent-slack is not installed` | Run step 1 again and open a new terminal |
| `invalid_auth` or `not_authed` | `agent-slack auth import-desktop` |
| No Slack desktop app | `agent-slack auth import-chrome` (macOS) or `import-firefox` |
| `channel_not_found` | Check that your account can open the link |
| Claude does not use the skill | Start a new session, or say "use wake-on-reply" |

## Development

```bash
cd skills/wake-on-reply/scripts && python3 -m unittest
```

Only the Python standard library is used. The Codex test runs when `codex` is installed; it uses a stub model, so it needs no API key. Issues and pull requests are welcome.

## License

[MIT](LICENSE). An unofficial project, not affiliated with Anthropic or Slack.
