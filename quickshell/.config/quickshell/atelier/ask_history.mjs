import { randomBytes } from "node:crypto";
import { isDeepStrictEqual } from "node:util";

export class HistoryError extends Error {}
export const RETENTION_DAYS = [0, 7, 30, 90];
const bounded = () => ({ signal: AbortSignal.timeout(15000) });
const missing = error => error?.name === "SessionNotFoundError" || error?.status === 404 || error?.statusCode === 404;

export class AskHistory {
    constructor({ connect, directory, verify, emit, retention, current, running, removed, now = Date.now }) {
        Object.assign(this, { connect, directory, verify, emit, retention, current, running, removed, now });
        this.items = []; this.cursor = null; this.filter = "active"; this.checkedAt = "";
        this.seen = new Set(); this.plan = null; this.busy = false; this.listing = false;
    }
    owns(session) {
        return session?.metadata?.["atelier-kind"] === "ask" && session.location?.directory === this.directory()
            && !session.parentID;
    }
    managed(session) {
        try { this.verify(session); return this.owns(session); } catch { return false; }
    }
    row(session, active = {}) {
        return { id: session.id, title: session.title || "Untitled Ask",
            updated: session.time?.updated || 0, archived: !!session.time?.archived,
            active: !!active[session.id], managed: this.managed(session) };
    }
    publish() {
        const data = { items: this.items, more: !!this.cursor && this.items.length < 500,
            limited: this.items.length >= 500, filter: this.filter, checkedAt: this.checkedAt };
        this.emit("ask-history", data);
        return data;
    }
    async list({ reset = false, filter = this.filter } = {}) {
        if (!["active", "archived", "all"].includes(filter)) throw new HistoryError("Choose a valid Ask history filter.");
        if (this.listing) throw new HistoryError("Ask history is already loading.");
        const fresh = reset || filter !== this.filter || !this.checkedAt;
        if (!fresh && (!this.cursor || this.items.length >= 500)) return this.publish();
        this.listing = true;
        try {
            if (fresh) this.cancel();
            const client = await this.connect();
            const [page, active] = await Promise.all([
                client.session.list(fresh ? { limit: 50, order: "desc", parentID: null,
                    directory: this.directory(), ...(filter === "all" ? {} : { archived: filter === "archived" }) }
                    : { cursor: this.cursor }, bounded()),
                client.session.active(bounded())
            ]);
            if (!Array.isArray(page.data) || !page.cursor || !active || typeof active !== "object" || Array.isArray(active))
                throw new HistoryError("Ask history could not be verified. Refresh before changing it.");
            const cursor = page.cursor.next || null;
            if (cursor && (typeof cursor !== "string" || cursor.length > 4096 || !fresh && this.seen.has(cursor)))
                throw new HistoryError("OpenCode returned an invalid history cursor. Refresh the history.");
            const items = page.data.filter(s => this.owns(s)).map(s => this.row(s, active));
            const combined = fresh ? [] : this.items.slice();
            for (const item of items) {
                const index = combined.findIndex(old => old.id === item.id);
                if (index < 0) combined.push(item); else combined[index] = item;
            }
            if (fresh) this.seen.clear();
            if (cursor) this.seen.add(cursor);
            this.items = combined.slice(0, 500); this.cursor = cursor; this.filter = filter;
            this.checkedAt = new Date(this.now()).toISOString();
            return this.publish();
        } finally { this.listing = false; }
    }
    lock() {
        if (this.busy || this.running()) throw new HistoryError("Wait for the current AI action before changing history.");
        this.busy = true;
    }
    async inspect(client, id, children = false) {
        if (typeof id !== "string" || !/^ses[A-Za-z0-9_-]+$/.test(id))
            throw new HistoryError("Choose a valid Ask conversation.");
        const session = await client.session.get({ sessionID: id }, bounded());
        if (!this.owns(session) || !this.managed(session))
            throw new HistoryError("Only unchanged Atelier Ask conversations in the neutral Ask location can be managed here.");
        if (children) {
            // Native removal is recursive. Refuse known child trees, including
            // child Work sessions outside the Ask directory.
            const page = await client.session.list({ parentID: id, limit: 1 }, bounded());
            if (!Array.isArray(page.data) || !page.cursor || page.data.length || page.cursor.next)
                throw new HistoryError("This conversation has child sessions or their status is unknown. Manage it in OpenCode.");
        }
        const active = await client.session.active(bounded());
        if (!active || typeof active !== "object" || Array.isArray(active) || active[id])
            throw new HistoryError("This Ask conversation is running or its activity is unknown. Interrupt or finish it in OpenCode first.");
        return session;
    }
    cancel() { this.plan = null; this.emit("ask-history-plan", null); }
    async archive(id, archived) {
        if (typeof archived !== "boolean") throw new HistoryError("Choose archive or restore explicitly.");
        this.lock();
        try {
            this.cancel();
            const client = await this.connect();
            await this.inspect(client, id);
            await client.session.update({ sessionID: id, archived }, bounded());
            const session = await client.session.get({ sessionID: id }, bounded());
            if (!this.owns(session) || !!session.time?.archived !== archived)
                throw new HistoryError("Archive state could not be verified. Refresh; nothing was retried.");
            this.cancel();
            if (archived) this.removed(id);
            await this.list({ reset: true });
        } finally { this.busy = false; }
    }
    async review(id = null) {
        this.lock();
        try {
            this.cancel();
            const client = await this.connect(), days = this.retention();
            if (id !== null && !this.items.some(item => item.id === id))
                throw new HistoryError("Choose a conversation from the loaded Ask history.");
            if (id === null && !days)
                throw new HistoryError("Retention is set to keep forever. Choose and save a retention period first.");
            const cutoff = this.now() - days * 86400000;
            const candidates = id !== null ? this.items.filter(item => item.id === id)
                : this.items.filter(item => item.managed && !item.active && item.id !== this.current()
                    && Number.isFinite(item.updated) && item.updated > 0 && item.updated < cutoff).slice(0, 10);
            const snapshots = [], skipped = [];
            for (const item of candidates) {
                try {
                    const session = await this.inspect(client, item.id, true);
                    if (id === null && (!Number.isFinite(session.time?.updated) || session.time.updated <= 0
                            || session.time.updated >= cutoff || session.id === this.current())) continue;
                    snapshots.push(structuredClone(session));
                } catch (error) {
                    if (id !== null || !(error instanceof HistoryError)) throw error;
                    skipped.push({ id: item.id, reason: error.message });
                }
            }
            this.plan = snapshots.length ? { token: randomBytes(24).toString("hex"), snapshots,
                expires: this.now() + 300000, retentionDays: id === null ? days : null } : null;
            this.emit("ask-history-plan", this.plan ? { token: this.plan.token,
                items: snapshots.map(session => this.row(session)), retentionDays: this.plan.retentionDays,
                skipped, expires: this.plan.expires } : { token: "", items: [], skipped });
        } finally { this.busy = false; }
    }
    async remove(token) {
        this.lock();
        const plan = this.plan;
        try {
            // Consume even failed confirmations. Retrying always requires a new review.
            this.cancel();
            if (!plan || typeof token !== "string" || token !== plan.token || this.now() > plan.expires)
                throw new HistoryError("Deletion review is missing or expired. Review the exact conversations again.");
            if (plan.retentionDays !== null && plan.retentionDays !== this.retention())
                throw new HistoryError("Retention changed after review. Review a new cleanup plan.");
            const client = await this.connect();
            for (const snapshot of plan.snapshots) {
                const current = await this.inspect(client, snapshot.id, true);
                if (!isDeepStrictEqual(snapshot, current))
                    throw new HistoryError("A conversation changed after review. Nothing was deleted; review again.");
            }
            for (const snapshot of plan.snapshots) {
                const current = await this.inspect(client, snapshot.id, true);
                if (!isDeepStrictEqual(snapshot, current))
                    throw new HistoryError("A conversation changed during cleanup. Deletion stopped; refresh before reviewing again.");
                await client.session.remove({ sessionID: snapshot.id }, bounded());
                try {
                    await client.session.get({ sessionID: snapshot.id }, bounded());
                } catch (error) {
                    if (!missing(error)) throw error;
                    this.removed(snapshot.id);
                    continue;
                }
                throw new HistoryError("OpenCode did not confirm deletion. Refresh before trying anything else.");
            }
            this.emit("notice", { message: "Reviewed Ask conversations were deleted from OpenCode. Work sessions were not selected." });
        } finally {
            try { await this.list({ reset: true }); } catch {
                this.emit("notice", { level: "error", message: "History could not be refreshed. Any deletion outcome must be checked in OpenCode; nothing was retried." });
            }
            this.busy = false;
        }
    }
}
