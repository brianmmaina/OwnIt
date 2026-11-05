// The three sidebar views (Commits, Review, Explainer). Each is a small webview running media/views.js; the
// extension sends each one its whole state, and the page sends back what the engineer clicked.
import * as crypto from "crypto";
import * as vscode from "vscode";

export type Kind = "commits" | "review" | "chat" | "settings";

export class View implements vscode.WebviewViewProvider {
  private view?: vscode.WebviewView;
  private last?: unknown;

  constructor(
    private readonly extensionUri: vscode.Uri,
    readonly kind: Kind,
    private readonly onMessage: (message: any) => void,
  ) {}

  get visible(): boolean {
    return this.view?.visible ?? false;
  }

  resolveWebviewView(view: vscode.WebviewView): void {
    this.view = view;
    attach(view.webview, this.extensionUri, this.kind, () => this.last, this.onMessage);
    view.onDidDispose(() => (this.view = undefined));
    this.resolved?.();
  }

  /** Called once the view first appears (used to widen the sidebar once). */
  resolved?: () => void;

  post(state: unknown): void {
    this.last = state;
    this.view?.webview.postMessage(state);
  }

  reveal(): void {
    this.view?.show(true);
  }

  /** The number on the Explain icon in the activity bar (0 hides it). */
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

  /** Shows the chat in the right column without taking focus from the diff. */
  reveal(): void {
    if (this.panel) {
      this.panel.reveal(vscode.ViewColumn.Two, true);
      return;
    }
    const media = vscode.Uri.joinPath(this.extensionUri, "media");
    this.panel = vscode.window.createWebviewPanel(
      "explain.chat",
      "Explainer",
      { viewColumn: vscode.ViewColumn.Two, preserveFocus: true },
      { enableScripts: true, retainContextWhenHidden: true, localResourceRoots: [media] },
    );
    this.panel.iconPath = vscode.Uri.joinPath(media, "explain.svg");
    attach(this.panel.webview, this.extensionUri, "chat", () => this.last, this.onMessage);
    this.panel.onDidDispose(() => (this.panel = undefined));
  }
}

/** Explain's settings as an editor tab (the gear on the Commits view). */
export class SettingsPanel {
  private panel?: vscode.WebviewPanel;
  private last?: unknown;

  constructor(
    private readonly extensionUri: vscode.Uri,
    private readonly onMessage: (message: any) => void,
  ) {}

  get open(): boolean {
    return this.panel !== undefined;
  }

  post(state: unknown): void {
    this.last = state;
    this.panel?.webview.postMessage(state);
  }

  reveal(): void {
    if (this.panel) {
      this.panel.reveal(vscode.ViewColumn.One);
      return;
    }
    const media = vscode.Uri.joinPath(this.extensionUri, "media");
    this.panel = vscode.window.createWebviewPanel("explain.settings", "Explain Settings", vscode.ViewColumn.One,
      { enableScripts: true, localResourceRoots: [media] });
    this.panel.iconPath = vscode.Uri.joinPath(media, "explain.svg");
    attach(this.panel.webview, this.extensionUri, "settings", () => this.last, this.onMessage);
    this.panel.onDidDispose(() => (this.panel = undefined));
  }
}

function attach(
  webview: vscode.Webview,
  extensionUri: vscode.Uri,
  kind: Kind,
  last: () => unknown,
  onMessage: (message: any) => void,
): void {
  const media = vscode.Uri.joinPath(extensionUri, "media");
  webview.options = { enableScripts: true, localResourceRoots: [media] };
  const nonce = crypto.randomBytes(16).toString("base64");
  const csp = [
    "default-src 'none'",
    `style-src ${webview.cspSource} 'unsafe-inline'`,
    `img-src ${webview.cspSource} https: data:`,
    `script-src 'nonce-${nonce}'`,
  ].join("; ");
  const theme = webview.asWebviewUri(vscode.Uri.joinPath(media, "theme.css"));
  const css = webview.asWebviewUri(vscode.Uri.joinPath(media, "views.css"));
  const js = webview.asWebviewUri(vscode.Uri.joinPath(media, "views.js"));
  webview.html = `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="${theme}"><link rel="stylesheet" href="${css}"></head>
<body data-view="${kind}"><div id="app"></div>
<script nonce="${nonce}" src="${js}"></script></body></html>`;
  webview.onDidReceiveMessage((message) => {
    if (message?.type === "ready") {
      const state = last();
      if (state !== undefined) {
        webview.postMessage(state);
      }
    } else {
      onMessage(message);
    }
  });
}
