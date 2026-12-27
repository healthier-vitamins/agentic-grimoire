---
name: chat-id
description: Print the current Codex or Claude Code chat's session ID. Use when the user asks for this chat's ID.
---

Identify the app running this chat from your runtime context. The app determines
which variable holds the ID, regardless of the model running inside it.

Run the matching command in the current chat's shell. Do not delegate it.

- Codex, including Astra models

  ```sh
  printenv CODEX_THREAD_ID
  ```

- Claude Code

  ```sh
  printenv CLAUDE_CODE_SESSION_ID
  ```

Reply with the ID alone, in a code span, so it is easy to copy.

If the app is unknown, say you cannot identify the app and stop. If its variable
is unset or empty, name that variable and stop. Do not fall back to another app's
variable or guess from transcript files. The newest transcript can belong to
another open chat.
