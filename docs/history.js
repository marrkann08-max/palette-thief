// Undo and redo: a list of snapshots and a cursor. No DOM, so Node can test it.

export class History {
  constructor(limit = 100) {
    this.limit = limit;
    this.items = [];
    this.at = -1;
  }

  /** Record a snapshot (a plain object). Identical consecutive snapshots are recorded once. Drops anything redoable. */
  push(snapshot) {
    const { label, ...state } = snapshot;   // the label says what changed; it is not part of the state
    const json = JSON.stringify(state);
    if (this.at >= 0 && this.items[this.at].json === json) return false;
    this.items.length = this.at + 1;
    this.items.push({ json, label });
    if (this.items.length > this.limit) this.items.shift();
    this.at = this.items.length - 1;
    return true;
  }

  get canUndo() { return this.at > 0; }
  get canRedo() { return this.at < this.items.length - 1; }

  /** The snapshot to restore, or null. */
  undo() { return this.canUndo ? JSON.parse(this.items[--this.at].json) : null; }
  redo() { return this.canRedo ? JSON.parse(this.items[++this.at].json) : null; }

  /** What undo and redo would change (the label of the step undone or redone). */
  get undoLabel() { return this.canUndo ? this.items[this.at].label : null; }
  get redoLabel() { return this.canRedo ? this.items[this.at + 1].label : null; }

  clear() { this.items = []; this.at = -1; }
}
