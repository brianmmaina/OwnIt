// Explain VS Code extension. Holds no state: it watches the ledger and calls the CLI.
// Sprint 5: plan tree (TreeDataProvider), batch diff (vscode.diff), notes (CommentController).
// Sprint 6: overview webview and verdict buttons.
import * as vscode from "vscode";

const COMMANDS = ["init", "verify", "patch", "reject", "steer", "openPlan"];

export function activate(context: vscode.ExtensionContext): void {
  for (const name of COMMANDS) {
    context.subscriptions.push(
      vscode.commands.registerCommand(`explain.${name}`, () =>
        vscode.window.showInformationMessage(`Explain: ${name} is not implemented yet.`),
      ),
    );
  }
}

export function deactivate(): void {}
