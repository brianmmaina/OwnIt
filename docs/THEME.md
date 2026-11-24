# Theme

The Explain panel should look like one tool, not a set of separate views. These rules keep it that way.
The tokens live in `vscode/media/theme.css`. Every webview loads it before `views.css`.

## Rule 1: tokens only

Views use `--ex-*` tokens. Never use a hex value, `rgb()` or a raw `--vscode-*` color in `views.css`,
`views.js` or inline styles. A new color means a new token in `theme.css`, built on a VS Code theme
variable, so light, dark and high-contrast themes all keep working.

## Rule 2: one color, one meaning

| Token | Meaning | Used for |
| --- | --- | --- |
| `--ex-approve` (green) | approved, on B, passed | B's lane, approved dots, "approved" tags, a passed pre-flight check |
| `--ex-patch` (orange) | patch, needs the engineer | patch dots and entries, the coder-waiting banner |
| `--ex-reject` (red) | reject, dropped, failed | rejected and doomed commits, a missed pre-flight answer |
| `--ex-next` (blue) | up for review, in progress | the next commit, progress text, the pre-flight card |
| `--ex-pending` (grey) | written, not reviewed | A's lane, unreviewed dots |

Don't use a verdict color for decoration. If something is green, it means approved.
Each one has a `-tint` for backgrounds behind text, e.g. a tag is `--ex-approve` text on `--ex-approve-tint`.

## Rule 3: buttons

- Primary (`--ex-button-*`): the one action the engineer is expected to take next, e.g. Approve or Start. At most one per view.
- Secondary (`--ex-button2-*`): every other action (Patch, Reject, Open all, Cancel).
- `button.danger`: destructive (Discard feature). Always behind a confirmation.
- A locked button (e.g. Approve before every file has been read) is `disabled` and says why next to it,
  for example "Read 2 more files to unlock".

## Rule 4: shape and spacing

- `--ex-radius` (3px) for rows, tags and buttons. `--ex-radius-lg` (6px) for chat bubbles, cards and banners.
- `--ex-gap` between controls in a row, `--ex-pad` inside cards and banners.
- Motion is `--ex-motion`. It is used only when a commit moves between lanes, never for decoration.

## Rule 5: type

- `--ex-font` / `--ex-font-size` follow the editor UI. `--ex-mono` for shas, paths and code.
- Secondary text is `--ex-muted` at `--ex-small`. Section headings are small caps in `--ex-muted` (`.heading`).

## Rule 6: copy

- Commits are named `#<step> · <short sha> · <subject>`.
- Buttons are verbs: Approve, Patch, Reject, Start, Continue.
- Status text says what happens next ("Approve unlocks after you scroll through 3 files"), not just a state.
