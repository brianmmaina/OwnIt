// The sidebar views (Commits, Review) and the editor-tab pages (Explainer chat, Settings). Each is a small webview
// running media/views.js; the extension sends each one its whole state, and the page sends back what was clicked.
import * as crypto from "crypto";
import * as vscode from "vscode";

const CHAT_VIEW = "ownit.chat";

/** The editor group the Explainer chat sits in, if it is open. */
function chatGroup(): vscode.TabGroup | undefined {
  return vscode.window.tabGroups.all.find((g) => g.tabs.some((t) =>
    t.input instanceof vscode.TabInputWebview && t.input.viewType.endsWith(CHAT_VIEW)));
}

/** The column files and diffs open in: always the one left of the chat, so the chat never moves. When the files'
 * group has been closed (the chat is now the first group), a new group is made to its left. */
export async function filesColumn(): Promise<vscode.ViewColumn> {
  if (chatGroup()?.viewColumn === vscode.ViewColumn.One) {
    await vscode.commands.executeCommand("workbench.action.focusFirstEditorGroup");
    await vscode.commands.executeCommand("workbench.action.newGroupLeft");
  }
  return vscode.ViewColumn.One;
}

export type Kind = "commits" | "review" | "chat" | "settings";

export class View implements vscode.WebviewViewProvider {
  private view?: vscode.WebviewView;
  private last = new Map<string, unknown>(); // per pane, replayed when the page (re)loads

  constructor(
    private readonly extensionUri: vscode.Uri,
    readonly kind: Kind,
    private readonly onMessage: (message: any) => void,
  ) {}

  resolveWebviewView(view: vscode.WebviewView): void {
    this.view = view;
    attach(view.webview, this.extensionUri, this.kind, () => [...this.last.values()], this.onMessage);
    view.onDidDispose(() => (this.view = undefined));
    this.resolved?.();
  }

  /** Called once the view first appears (used to widen the sidebar once). */
  resolved?: () => void;

  post(state: unknown, pane = "main"): void {
    this.last.set(pane, state);
    this.view?.webview.postMessage(state);
  }

  reveal(): void {
    this.view?.show(true);
  }

  /** Another part of this view (e.g. Review below the graph), posted to with its own state. */
  pane(name: string): { post(state: object): void; reveal(): void } {
    return { post: (state) => this.post({ ...state, pane: name }, name), reveal: () => this.reveal() };
  }

  /** The number on the OwnIt icon in the activity bar (0 hides it). */
  badge(value: number, tooltip: string): void {
    if (this.view) {
      this.view.badge = value ? { value, tooltip } : undefined;
    }
  }
}

/** The Explainer chat as an editor column on the right of the diff. Reopened when the engineer closed it. */
export class ChatPanel {
  private panel?: vscode.WebviewPanel;
  private last?: unknown;

  constructor(
    private readonly extensionUri: vscode.Uri,
    private readonly onMessage: (message: any) => void,
  ) {}

  post(state: unknown): void {
    this.last = state;
    this.panel?.webview.postMessage(state);
  }

  /** A one-off instruction (e.g. scroll to a commit), not replayed when the panel reopens. */
  tell(message: unknown): void {
    this.panel?.webview.postMessage(message);
  }

  /** Shows the chat where it is (first time: the right column) without taking focus from the diff. */
  reveal(): void {
    if (this.panel) {
      this.panel.reveal(this.panel.viewColumn, true);
      return;
    }
    const media = vscode.Uri.joinPath(this.extensionUri, "media");
    const before = vscode.window.tabGroups.activeTabGroup.viewColumn;
    this.panel = vscode.window.createWebviewPanel(
      CHAT_VIEW,
      "Explainer",
      { viewColumn: vscode.ViewColumn.Two, preserveFocus: false },
      { enableScripts: true, retainContextWhenHidden: true, localResourceRoots: [media] },
    );
    // Lock the chat's group, so files opened from the Explorer, search or links never land on top of it; then give
    // focus back to the group that had it.
    void vscode.commands.executeCommand("workbench.action.lockEditorGroup").then(() => {
      if (before !== this.panel?.viewColumn) {
        void vscode.commands.executeCommand("workbench.action.focusFirstEditorGroup");
      }
    });
    this.panel.iconPath = vscode.Uri.joinPath(media, "icon.png");
    attach(this.panel.webview, this.extensionUri, "chat", () => this.last, this.onMessage);
    this.panel.onDidDispose(() => (this.panel = undefined));
  }
}

/** OwnIt's settings as an editor tab (the gear on the Commits view). */
export class SettingsPanel {
  private panel?: vscode.WebviewPanel;
  private last?: unknown;

  constructor(
    private readonly extensionUri: vscode.Uri,
    private readonly onMessage: (message: any) => void,
  ) {}


  post(state: unknown): void {
    this.last = state;
    this.panel?.webview.postMessage(state);
  }

  async reveal(): Promise<void> {
    if (this.panel) {
      this.panel.reveal(this.panel.viewColumn);
      return;
    }
    const media = vscode.Uri.joinPath(this.extensionUri, "media");
    this.panel = vscode.window.createWebviewPanel("ownit.settings", "OwnIt Settings", await filesColumn(),
      { enableScripts: true, localResourceRoots: [media] });
    this.panel.iconPath = vscode.Uri.joinPath(media, "icon.png");
    attach(this.panel.webview, this.extensionUri, "settings", () => this.last, this.onMessage);
    this.panel.onDidDispose(() => (this.panel = undefined));
  }
}

function attach(
  webview: vscode.Webview,
  extensionUri: vscode.Uri,
  kind: Kind,
  last: () => unknown, // a state, or a list of them (one per pane) to replay in order
  onMessage: (message: any) => void,
): void {
  const media = vscode.Uri.joinPath(extensionUri, "media");
  webview.options = { enableScripts: true, localResourceRoots: [media] };
  const nonce = crypto.randomBytes(16).toString("base64");
  const csp = [
    "default-src 'none'",
    `style-src ${webview.cspSource} 'unsafe-inline'`,
    // No https: here. The chat draws markdown an agent wrote, and an image address is enough to send whatever
    // the agent put in it (a file it read) to any server, without a click.
    `img-src ${webview.cspSource} data:`,
    `script-src 'nonce-${nonce}'`,
  ].join("; ");
  const theme = webview.asWebviewUri(vscode.Uri.joinPath(media, "theme.css"));
  const css = webview.asWebviewUri(vscode.Uri.joinPath(media, "views.css"));
  const js = webview.asWebviewUri(vscode.Uri.joinPath(media, "views.js"));
  // Only the chat draws diagrams (```mermaid blocks from the explainer; flowcharts via Pele); the sidebar views stay light.
  const mermaid = kind === "chat"
    ? ["pele.global.js", "mermaid.min.js"]
      .map((file) => `<script nonce="${nonce}" src="${webview.asWebviewUri(vscode.Uri.joinPath(media, file))}"></script>`)
      .join("")
    : "";
  webview.html = `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="${theme}"><link rel="stylesheet" href="${css}"></head>
<body data-view="${kind}"><div id="app"></div>${kind === "commits" ? `<div id="review" class="review-pane"></div>` : ""}
${mermaid}<script nonce="${nonce}" src="${js}"></script></body></html>`;
  webview.onDidReceiveMessage((message) => {
    if (message?.type === "ready") {
      const state = last();
      (Array.isArray(state) ? state : state === undefined ? [] : [state]).forEach((s) => webview.postMessage(s));
    } else {
      onMessage(message);
    }
  });
}
