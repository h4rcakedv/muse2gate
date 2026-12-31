import { useCallback, useState, type FormEvent } from "react";
import {
  ArrowRight, BarChart3, Copy, Download, FolderOpen, Lock, Plus, RefreshCw,
  Search, ShieldCheck, Trash2, Upload, Users, Zap,
} from "lucide-react";
import { Button } from "@/components/motion/button/base";
import { Badge, type Notify } from "@/components/console/primitives";
import { accountName, remaining, type Accounts } from "@/components/console/accounts";
import { useResource } from "@/hooks/use-resource";
import { errorText, type ConsoleApi } from "@/lib/api";
import { formatNumber } from "@/lib/language";

export function Stats7DayPanel({ api, onOpenStats }: { api: ConsoleApi; onOpenStats?: () => void }) {
  const loadStats = useCallback((signal: AbortSignal) => api.statsSummary(7, signal), [api]);
  const stats = useResource(loadStats);
  const data = stats.data;
  const maxTotal = Math.max(
    1,
    ...(data?.days ?? []).map(
      (d) => d.auto_approved + d.manual_held + d.purchase_held + d.failed,
    ),
  );

  return (
    <section className="panel data-panel stats-panel" aria-labelledby="stats-7d-title">
      <div className="panel-inline-head">
        <div className="section-heading">
          <BarChart3 size={18} aria-hidden="true" />
          <h2 id="stats-7d-title">Statistik 7 Hari</h2>
        </div>
        <div className="inline-actions">
          {onOpenStats && (
            <Button variant="ghost" size="sm" onClick={onOpenStats}>
              Lihat rincian <ArrowRight size={14} aria-hidden="true" />
            </Button>
          )}
          <Button variant="ghost" size="sm" onClick={() => void stats.refresh()} disabled={stats.loading}>
            <RefreshCw size={14} className={stats.loading ? "motion-safe:animate-spin" : ""} aria-hidden="true" />
            Muat ulang
          </Button>
        </div>
      </div>
      {data && (
        <>
          <div className="stats-totals">
            <div><span>Auto-approve</span><strong className="stat-ok">{formatNumber(data.totals.auto_approved)}</strong></div>
            <div><span>Manual</span><strong>{formatNumber(data.totals.manual_held)}</strong></div>
            <div><span>Pembelian</span><strong className="stat-warn">{formatNumber(data.totals.purchase_held)}</strong></div>
            <div><span>Gagal</span><strong className="stat-bad">{formatNumber(data.totals.failed)}</strong></div>
            <div><span>Push</span><strong>{formatNumber(data.totals.pushes)}</strong></div>
          </div>
          <div className="stats-bars" role="img" aria-label="Grafik aktivitas approval 7 hari terakhir">
            {data.days.map((day) => {
              const total = day.auto_approved + day.manual_held + day.purchase_held + day.failed;
              const hAuto = (day.auto_approved / maxTotal) * 100;
              const hMan = ((day.manual_held + day.purchase_held) / maxTotal) * 100;
              const hFail = (day.failed / maxTotal) * 100;
              return (
                <div className="stats-col" key={day.date} title={`${day.date}: ${total} approval (${day.auto_approved} auto, ${day.manual_held + day.purchase_held} manual, ${day.failed} gagal)`}>
                  <div className="stats-track">
                    {hFail > 0 && <span className="bar-fail" style={{ height: `${hFail}%` }} />}
                    {hMan > 0 && <span className="bar-manual" style={{ height: `${hMan}%` }} />}
                    {hAuto > 0 && <span className="bar-auto" style={{ height: `${hAuto}%` }} />}
                  </div>
                  <span className="stats-day technical">{day.date.slice(5)}</span>
                </div>
              );
            })}
          </div>
        </>
      )}
    </section>
  );
}

export function MonitorGridPanel({ accounts, activeId, onOpenAccounts }: {
  accounts: Accounts;
  activeId: string;
  onOpenAccounts: () => void;
}) {
  const rows = accounts.data ?? [];
  if (!rows.length) return null;

  return (
    <section className="panel data-panel" aria-labelledby="monitor-grid-title">
      <div className="panel-inline-head">
        <div className="section-heading">
          <Users size={18} aria-hidden="true" />
          <h2 id="monitor-grid-title">Mode Pantau Akun</h2>
        </div>
        <Button variant="ghost" size="sm" onClick={onOpenAccounts}>Kelola akun</Button>
      </div>
      <div className="monitor-grid">
        {rows.map((item) => {
          const online = item.connected && item.authenticated && !item.expired;
          const pct = item.quota?.remaining_percent ?? 0;
          return (
            <button
              type="button"
              key={item.id}
              className="monitor-card"
              data-active={item.id === activeId}
              onClick={() => (item.id === activeId ? onOpenAccounts() : void accounts.switchTo(item))}
            >
              <div className="monitor-card-head">
                <strong>{accountName(item)}</strong>
                <Badge tone={item.expired ? "danger" : online ? "success" : "neutral"}>
                  {item.expired ? "Expired" : online ? "Aktif" : "Tidur"}
                </Badge>
              </div>
              <div className="monitor-quota-row">
                <span>Sisa kuota</span>
                <strong>{item.quota ? remaining(item) : "Belum terbaca"}</strong>
              </div>
              <div className="quota-track"><span style={{ width: `${pct}%` }} /></div>
              <div className="monitor-meta">
                <span>{item.yolo_mode ? "YOLO ON" : "Aturan"}</span>
                {item.quota?.topup_balance != null && (
                  <span>+{formatNumber(item.quota.topup_balance)}</span>
                )}
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}

export function ApprovalRuleTester({ api, notify }: { api: ConsoleApi; notify: Notify }) {
  const [loading, setLoading] = useState(false);
  const [results, setResults] = useState<Awaited<ReturnType<ConsoleApi["testRecentApprovals"]>> | null>(null);

  async function runTest() {
    setLoading(true);
    try {
      const res = await api.testRecentApprovals();
      setResults(res);
    } catch (err) {
      notify({ title: "Gagal menguji aturan approval", description: errorText(err), status: "error" });
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="panel data-panel" aria-labelledby="rule-tester-title">
      <div className="panel-inline-head">
        <div className="section-heading">
          <ShieldCheck size={18} aria-hidden="true" />
          <h2 id="rule-tester-title">Tester Aturan Auto-Approve</h2>
        </div>
        <Button variant="outline" size="sm" onClick={() => void runTest()} disabled={loading}>
          <RefreshCw size={14} className={loading ? "motion-safe:animate-spin" : ""} />
          Uji Kartu Terakhir
        </Button>
      </div>
      <p className="muted-note">
        Aturan metode konektor didukung di <code>trusted_actions</code>, misalnya <code>facebook_cli:comment.add</code> atau <code>cloudflare_cli:*</code>.
      </p>
      {results && (
        <div className="tester-list">
          {!results.results.length && <p className="muted-note">Belum ada kartu approval terbaru.</p>}
          {results.results.map((item) => (
            <div key={item.approval_id} className="tester-row">
              <div className="tester-main">
                <strong>{item.title}</strong>
                <span className="technical muted-note">
                  {item.connector_method ?? item.hosts.join(", ") ?? "—"}
                </span>
              </div>
              <div className="tester-badges">
                {item.is_purchase && <Badge tone="danger">Pembelian</Badge>}
                <Badge tone={item.decision === "auto_approve" ? "success" : "warning"}>
                  {item.decision === "auto_approve" ? (
                    <><Zap size={12} aria-hidden="true" /> Auto ({item.reason})</>
                  ) : (
                    <>Manual ({item.reason})</>
                  )}
                </Badge>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

export function ContentStockPanel({ api, notify }: { api: ConsoleApi; notify: Notify }) {
  const resource = useResource(api.getContents);
  const [query, setQuery] = useState("");
  const [folder, setFolder] = useState("Umum");
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);

  const items = resource.data?.items ?? [];
  const filtered = items.filter((item) => {
    const q = query.trim().toLowerCase();
    if (!q) return true;
    return item.title.toLowerCase().includes(q)
      || item.folder.toLowerCase().includes(q)
      || item.text.toLowerCase().includes(q);
  });

  async function persist(next: typeof items, okTitle: string) {
    setSaving(true);
    try {
      const saved = await api.saveContents(next);
      resource.update(() => saved);
      notify({ title: okTitle, status: "success" });
    } catch (err) {
      notify({ title: "Gagal menyimpan stok konten", description: errorText(err), status: "error" });
    } finally {
      setSaving(false);
    }
  }

  function addItem(event: FormEvent) {
    event.preventDefault();
    if (!text.trim() || saving) return;
    const entry = {
      id: `${Date.now().toString(36)}`,
      folder: folder.trim() || "Umum",
      title: title.trim() || text.trim().slice(0, 40),
      text: text.trim(),
    };
    void persist([entry, ...items], "Template ditambahkan");
    setTitle("");
    setText("");
  }

  function exportJson() {
    const blob = new Blob([JSON.stringify({ items }, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "muse2gate-stok-konten.json";
    a.click();
    URL.revokeObjectURL(url);
  }

  function importJson(file: File | undefined) {
    if (!file) return;
    void file.text().then((raw) => {
      try {
        const parsed = JSON.parse(raw);
        const imported = Array.isArray(parsed) ? parsed : parsed?.items;
        if (!Array.isArray(imported)) throw new Error("Format tidak valid");
        void persist([...imported, ...items], `Berhasil impor ${imported.length} item`);
      } catch {
        notify({ title: "File JSON stok konten tidak valid", status: "error" });
      }
    });
  }

  return (
    <section className="panel data-panel" aria-labelledby="content-stock-title">
      <div className="panel-inline-head">
        <div className="section-heading">
          <FolderOpen size={18} aria-hidden="true" />
          <h2 id="content-stock-title">Stok Konten & Template Prompt</h2>
        </div>
        <div className="inline-actions">
          <Button variant="outline" size="sm" onClick={exportJson} disabled={!items.length}>
            <Download size={14} />Ekspor JSON
          </Button>
          <label className="file-btn">
            <Upload size={14} />Impor
            <input type="file" accept="application/json" hidden onChange={(e) => importJson(e.target.files?.[0])} />
          </label>
        </div>
      </div>

      <form className="stock-form" onSubmit={addItem}>
        <input value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="Folder" maxLength={40} />
        <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Judul singkat" maxLength={80} />
        <textarea value={text} onChange={(e) => setText(e.target.value)} placeholder="Isi prompt atau draf komentar..." rows={2} />
        <Button type="submit" size="sm" disabled={saving || !text.trim()}>
          <Plus size={14} />Simpan
        </Button>
      </form>

      <div className="stock-search">
        <Search size={14} aria-hidden="true" />
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Cari template atau folder..." />
      </div>

      <div className="stock-list">
        {!filtered.length && <p className="muted-note">Belum ada template tersimpan.</p>}
        {filtered.map((item) => (
          <div className="stock-row" key={item.id}>
            <div className="stock-main">
              <div className="stock-head">
                <Badge>{item.folder}</Badge>
                <strong>{item.title}</strong>
              </div>
              <p>{item.text}</p>
            </div>
            <div className="inline-actions">
              <Button variant="ghost" size="icon" title="Salin" aria-label={`Salin ${item.title}`}
                onClick={() => { void navigator.clipboard.writeText(item.text); notify({ title: "Disalin ke clipboard", status: "success" }); }}>
                <Copy size={14} />
              </Button>
              <Button variant="ghost" size="icon" title="Hapus" aria-label={`Hapus ${item.title}`}
                disabled={saving}
                onClick={() => void persist(items.filter((row) => row.id !== item.id), "Template dihapus")}>
                <Trash2 size={14} />
              </Button>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

export function EncryptedBackupPanel({ api, notify }: { api: ConsoleApi; notify: Notify }) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);

  async function doExport() {
    if (password.length < 4) {
      notify({ title: "Password backup minimal 4 karakter", status: "error" });
      return;
    }
    setBusy(true);
    try {
      const { bundle } = await api.exportEncryptedBackup(password);
      const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `muse2gate-backup-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      notify({ title: "Backup terenkripsi berhasil diunduh", status: "success" });
    } catch (err) {
      notify({ title: "Gagal membuat backup", description: errorText(err), status: "error" });
    } finally {
      setBusy(false);
    }
  }

  async function doImport(file: File | undefined) {
    if (!file) return;
    if (password.length < 4) {
      notify({ title: "Masukkan password backup dulu", status: "error" });
      return;
    }
    setBusy(true);
    try {
      const bundle = JSON.parse(await file.text());
      const res = await api.importEncryptedBackup(password, bundle);
      notify({
        title: "Backup berhasil dipulihkan",
        description: `Stok konten: ${res.restored_contents} item${res.restored_rules ? ", aturan auto-approve dipulihkan" : ""}`,
        status: "success",
      });
    } catch (err) {
      notify({ title: "Gagal memulihkan backup", description: errorText(err), status: "error" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel data-panel" aria-labelledby="enc-backup-title">
      <div className="section-heading">
        <Lock size={18} aria-hidden="true" />
        <h2 id="enc-backup-title">Backup & Restore Terenkripsi (AES-256-GCM)</h2>
      </div>
      <p className="muted-note">
        Mencadangkan aturan auto-approve, interval polling, dan stok konten dalam satu file JSON terenkripsi password.
      </p>
      <div className="backup-row">
        <input
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="Password enkripsi (min. 4 karakter)"
          autoComplete="new-password"
        />
        <Button variant="outline" size="sm" disabled={busy} onClick={() => void doExport()}>
          <Download size={14} />Ekspor
        </Button>
        <label className="file-btn">
          <Upload size={14} />Impor
          <input type="file" accept="application/json" hidden disabled={busy} onChange={(e) => void doImport(e.target.files?.[0])} />
        </label>
      </div>
    </section>
  );
}
