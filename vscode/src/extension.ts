// Explain VS Code extension. Holds no state and never talks to a model: it watches the shared dir and
// refs (<git-common-dir>/explain/<feature>/) and calls the CLI (docs/CONTRACT.md, contract 2).
// MVP1: Start (explain start, then a `claude "/grill-me <feature>"` terminal docked beside the Explain view),
// commit diff + explanation, approve / patch / reject / steer buttons (they run `explain verdict` / `explain steer`).
import * as vscode from "vscode";

const COMMANDS = ["init", "start", "approve", "patch", "reject", "steer", "openPlan"];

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
