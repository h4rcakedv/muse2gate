import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertCircle,
  ArrowRight,
  BarChart3,
  CalendarDays,
  CheckCircle2,
  Clock3,
  Download,
  Globe,
  MessageSquare,
  RefreshCw,
  Server,
  ShieldCheck,
  TrendingUp,
} from "lucide-react";
import { Button } from "@/components/motion/button/base";
import { Badge, Busy, PageHeading, Trouble } from "@/components/console/primitives";
import { useResource, type Resource } from "@/hooks/use-resource";
import { errorText, type ConsoleApi } from "@/lib/api";
import { imChannels } from "@/lib/channels";
import type { StatsDay, StatsSummary, Status } from "@/lib/contracts";
import { formatNumber } from "@/lib/language";
import { stampLabel, timeLabel } from "@/lib/presentation";

type RangeDays = 1 | 7 | 14 | 30;
type ChartMode = "bar" | "line";
type SeriesKey = "push" | "auto" | "manual" | "fail";
type ActivityFilter = "all" | "approval" | "push" | "error";
type NavTarget = "activity" | "approvals" | "settings" | "cookie" | "overview" | "chat" | "info";

const RANGES: Array<{ value: RangeDays; label: string; desc: string }> = [
  { value: 1, label: "24j", desc: "24 jam terakhir" },
  { value: 7, label: "7h", desc: "7 hari terakhir" },
  { value: 14, label: "14h", desc: "14 hari terakhir" },
  { value: 30, label: "30h", desc: "30 hari terakhir" },
];

const SERIES_META: Array<{ key: SeriesKey; label: string; swatchClass: string }> = [
  { key: "push", label: "Push", swatchClass: "swatch-push" },
  { key: "auto", label: "Otomatis", swatchClass: "swatch-auto" },
  { key: "manual", label: "Manual / Beli", swatchClass: "swatch-manual" },
  { key: "fail", label: "Gagal", swatchClass: "swatch-fail" },
];

const NO_IM_PREFIX = /^Tidak ditemukan penerima IM yang dapat dihubungi\.\s*/i;

function shortDate(isoDate: string): string {
  const datePart = isoDate.slice(0, 10);
  const parts = datePart.split("-");
  if (parts.length !== 3) return isoDate;
  const [, month, day] = parts;
  const months = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
  const idx = Number(month) - 1;
  return `${Number(day)} ${months[idx] ?? month}`;
}

function shortHour(isoDate: string): string {
  const d = new Date(isoDate);
  if (Number.isNaN(d.getTime())) return isoDate.slice(11, 16);
  const hh = String(d.getUTCHours()).padStart(2, "0");
  return `${hh}:00`;
}

function bucketLabel(iso: string, granularity: "hour" | "day"): string {
  return granularity === "hour" ? `${shortHour(iso)} UTC` : shortDate(iso);
}

function axisLabel(
  iso: string,
  range: RangeDays,
  granularity: "hour" | "day",
  index: number,
  total: number,
): string {
  if (granularity === "hour") {
    if (index === 0 || index === total - 1 || index % 4 === 0) return shortHour(iso);
    return "";
  }
  if (range === 7) return shortDate(iso);
  if (range === 14) {
    if (index === 0 || index === total - 1 || index % 3 === 0) return shortDate(iso);
    return "";
  }
  if (index === 0 || index === total - 1 || index % 6 === 0) return shortDate(iso);
  return "";
}

function relativeTime(iso: string): string {
  const ts = new Date(iso).getTime();
  if (Number.isNaN(ts)) return "";
  const diffSec = Math.max(0, Math.round((Date.now() - ts) / 1000));
  if (diffSec < 60) return "baru saja";
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin} mnt lalu`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr} jam lalu`;
  const diffDay = Math.floor(diffHr / 24);
  return `${diffDay} hari lalu`;
}

function kindLabel(kind: string): string {
  switch (kind) {
    case "approval":
      return "Persetujuan";
    case "push":
      return "Push";
    case "auth":
      return "Autentikasi";
    case "system":
      return "Sistem";
    case "channel":
      return "Kanal";
    case "network":
      return "Jaringan";
    default:
      return kind || "Aktivitas";
  }
}

function levelTone(level: string): "success" | "warning" | "danger" | "neutral" {
  if (level === "success") return "success";
  if (level === "warn") return "warning";
  if (level === "error") return "danger";
  return "neutral";
}

function formatDelta(current: number, previous: number | undefined): string | null {
  if (previous === undefined || previous <= 0) return null;
  const diff = current - previous;
  const pct = Math.round((diff / previous) * 100);
  if (pct === 0) return "sama dgn periode lalu";
  return `${pct > 0 ? "+" : ""}${pct}% vs periode lalu`;
}

function cleanActivityDetail(detail: string): { notice: string | null; text: string } {
  if (NO_IM_PREFIX.test(detail)) {
    return {
      notice: "Tanpa penerima IM",
      text: detail.replace(NO_IM_PREFIX, "").trim(),
    };
  }
  return { notice: null, text: detail };
}

function downloadBlob(content: string, filename: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function exportStatsJson(data: StatsSummary) {
  const dateTag = new Date().toISOString().slice(0, 10);
  const safePayload = {
    exported_at: new Date().toISOString(),
    range_days: data.range_days,
    granularity: data.granularity,
    timezone: data.timezone,
    totals: data.totals,
    avg_auto_approve_ms: data.avg_auto_approve_ms,
    top_sources: data.top_sources,
    approval_reasons: data.approval_reasons,
    days: data.days,
    heatmap_days: data.heatmap_days,
  };
  downloadBlob(
    JSON.stringify(safePayload, null, 2),
    `muse2gate-statistik-${data.range_days}h-${dateTag}.json`,
    "application/json",
  );
}

function exportStatsCsv(data: StatsSummary) {
  const dateTag = new Date().toISOString().slice(0, 10);
  const header = "waktu,push,auto_approved,manual_held,purchase_held,failed,handled_events,total_events";
  const rows = data.days.map((d) =>
    [d.date, d.pushes, d.auto_approved, d.manual_held, d.purchase_held, d.failed, d.handled_events, d.total_events].join(","),
  );
  downloadBlob(
    [header, ...rows].join("\n"),
    `muse2gate-statistik-${data.range_days}h-${dateTag}.csv`,
    "text/csv;charset=utf-8",
  );
}

function MetricCard({
  label,
  value,
  sub,
  delta,
  icon: Icon,
  tone = "default",
  action,
}: {
  label: string;
  value: string;
  sub: string;
  delta?: string | null;
  icon: typeof Activity;
  tone?: "default" | "success" | "warning" | "danger";
  action?: { label: string; onClick: () => void };
}) {
  return (
    <article className="cstat-kpi" data-tone={tone}>
      <div className="cstat-kpi-top">
        <span className="cstat-kpi-label">{label}</span>
        <span className="cstat-kpi-icon" aria-hidden="true">
          <Icon size={16} strokeWidth={1.75} />
        </span>
      </div>
      <div className="cstat-kpi-value-row">
        <strong className="cstat-kpi-value">{value}</strong>
        {delta && <span className="cstat-delta">{delta}</span>}
      </div>
      <p className="cstat-kpi-sub">{sub}</p>
      {action && (
        <button type="button" className="cstat-kpi-link" onClick={action.onClick}>
          {action.label} <ArrowRight size={13} aria-hidden="true" />
        </button>
      )}
    </article>
  );
}

function TrendChart({
  days,
  range,
  granularity,
  mode,
}: {
  days: StatsDay[];
  range: RangeDays;
  granularity: "hour" | "day";
  mode: ChartMode;
}) {
  const [visible, setVisible] = useState<Record<SeriesKey, boolean>>({
    push: true,
    auto: true,
    manual: true,
    fail: true,
  });
  const [hovered, setHovered] = useState<number | null>(null);
  const [activeIndex, setActiveIndex] = useState<number>(() => Math.max(0, days.length - 1));
  useEffect(() => {
    setActiveIndex(Math.max(0, days.length - 1));
    setHovered(null);
  }, [range, granularity, days.length]);
  const safeIndex = Math.min(activeIndex, Math.max(0, days.length - 1));
  const selected = days[safeIndex];

  const toggleSeries = (key: SeriesKey) => {
    setVisible((curr) => {
      const next = { ...curr, [key]: !curr[key] };
      if (!next.push && !next.auto && !next.manual && !next.fail) return curr;
      return next;
    });
  };

  const seriesTotal = useCallback(
    (d: StatsDay) => {
      let sum = 0;
      if (visible.push) sum += d.pushes;
      if (visible.auto) sum += d.auto_approved;
      if (visible.manual) sum += d.manual_held + d.purchase_held;
      if (visible.fail) sum += d.failed;
      return sum;
    },
    [visible],
  );

  const maxVal = useMemo(() => {
    let peak = 0;
    for (const d of days) {
      const val = mode === "line" ? d.total_events : seriesTotal(d);
      if (val > peak) peak = val;
    }
    return peak;
  }, [days, mode, seriesTotal]);

  const hasAnyData = maxVal > 0;
  const chartMax = Math.max(1, maxVal);

  const width = 680;
  const height = 220;
  const padLeft = 38;
  const padRight = 14;
  const padTop = 18;
  const padBottom = 32;
  const innerW = width - padLeft - padRight;
  const innerH = height - padTop - padBottom;

  const gridTicks = [0, Math.ceil(chartMax / 2), chartMax];
  const uniqueTicks = Array.from(new Set(gridTicks));

  const linePoints = days.map((d, i) => {
    const x = days.length <= 1 ? padLeft + innerW / 2 : padLeft + (i / (days.length - 1)) * innerW;
    const y = padTop + innerH - (d.total_events / chartMax) * innerH;
    return { x, y, d, i };
  });
  const linePath = linePoints.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
  const areaPath =
    linePoints.length > 0
      ? `${linePath} L${linePoints[linePoints.length - 1].x.toFixed(1)},${(padTop + innerH).toFixed(1)} L${linePoints[0].x.toFixed(1)},${(padTop + innerH).toFixed(1)} Z`
      : "";

  const slotW = days.length > 0 ? innerW / days.length : innerW;
  const barW = Math.max(4, Math.min(34, slotW * 0.58));

  const tooltipItem = hovered !== null ? days[hovered] : null;
  const tooltipPctX =
    hovered !== null && days.length > 0
      ? Math.max(14, Math.min(86, ((padLeft + slotW * hovered + slotW / 2) / width) * 100))
      : 50;

  return (
    <div className="cstat-chart-wrap">
      {!hasAnyData ? (
        <div className="cstat-empty-chart">
          <BarChart3 size={24} aria-hidden="true" />
          <p>
            Belum ada aktivitas tercatat pada rentang{" "}
            {granularity === "hour" ? "24 jam" : `${range} hari`} ini.
          </p>
          <span>Angka akan terisi otomatis saat pesan, push, atau persetujuan masuk ke basis data.</span>
        </div>
      ) : (
        <>
          <div className="cstat-svg-frame" onMouseLeave={() => setHovered(null)}>
            {tooltipItem && hovered !== null && (
              <div
                className="cstat-tooltip"
                style={{ left: `${tooltipPctX}%` }}
                role="status"
              >
                <strong>{bucketLabel(tooltipItem.date, granularity)}</strong>
                <div className="cstat-tooltip-grid">
                  {visible.push && <span>Push: <b>{tooltipItem.pushes}</b></span>}
                  {visible.auto && <span>Otomatis: <b>{tooltipItem.auto_approved}</b></span>}
                  {visible.manual && <span>Manual/Beli: <b>{tooltipItem.manual_held + tooltipItem.purchase_held}</b></span>}
                  {visible.fail && <span>Gagal: <b>{tooltipItem.failed}</b></span>}
                  {mode === "line" && <span>Total: <b>{tooltipItem.total_events}</b></span>}
                </div>
              </div>
            )}

            <svg
              viewBox={`0 0 ${width} ${height}`}
              className="cstat-svg"
              role="img"
              aria-label={`Grafik aktivitas ${granularity === "hour" ? "24 jam" : `${range} hari`} terakhir dalam tampilan ${mode === "bar" ? "batang" : "garis"}`}
            >
              {uniqueTicks.map((tick) => {
                const y = padTop + innerH - (tick / chartMax) * innerH;
                return (
                  <g key={tick}>
                    <line
                      x1={padLeft}
                      x2={width - padRight}
                      y1={y}
                      y2={y}
                      className="cstat-grid-line"
                    />
                    <text x={padLeft - 8} y={y + 4} textAnchor="end" className="cstat-axis-text">
                      {tick}
                    </text>
                  </g>
                );
              })}

              {mode === "line" ? (
                <>
                  <path d={areaPath} className="cstat-area" />
                  <path d={linePath} className="cstat-line" />
                  {linePoints.map(({ x, y, d, i }) => {
                    const isSel = i === safeIndex;
                    const label = axisLabel(d.date, range, granularity, i, days.length);
                    return (
                      <g
                        key={d.date}
                        className="cstat-point-group"
                        tabIndex={0}
                        role="button"
                        aria-label={`${bucketLabel(d.date, granularity)}: ${d.total_events} kejadian`}
                        onMouseEnter={() => {
                          setActiveIndex(i);
                          setHovered(i);
                        }}
                        onFocus={() => {
                          setActiveIndex(i);
                          setHovered(i);
                        }}
                        onBlur={() => setHovered(null)}
                        onClick={() => setActiveIndex(i)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            setActiveIndex(i);
                            setHovered(i);
                          }
                        }}
                      >
                        <rect
                          x={x - Math.max(10, slotW / 2)}
                          y={padTop}
                          width={Math.max(20, slotW)}
                          height={innerH}
                          fill="transparent"
                        />
                        {isSel && (
                          <line x1={x} x2={x} y1={padTop} y2={padTop + innerH} className="cstat-cursor-line" />
                        )}
                        <circle
                          cx={x}
                          cy={y}
                          r={isSel ? 5 : 3.2}
                          className="cstat-dot"
                          data-active={isSel}
                        />
                        {label && (
                          <text x={x} y={height - 10} textAnchor="middle" className="cstat-axis-text">
                            {label}
                          </text>
                        )}
                      </g>
                    );
                  })}
                </>
              ) : (
                days.map((d, i) => {
                  const centerX = padLeft + slotW * i + slotW / 2;
                  const x = centerX - barW / 2;
                  const isSel = i === safeIndex;
                  const label = axisLabel(d.date, range, granularity, i, days.length);

                  const segments = [
                    { key: "auto", show: visible.auto, val: d.auto_approved, cls: "cstat-seg-auto" },
                    { key: "manual", show: visible.manual, val: d.manual_held + d.purchase_held, cls: "cstat-seg-manual" },
                    { key: "fail", show: visible.fail, val: d.failed, cls: "cstat-seg-fail" },
                    { key: "push", show: visible.push, val: d.pushes, cls: "cstat-seg-push" },
                  ];

                  let yCursor = padTop + innerH;
                  const rects = segments
                    .filter((s) => s.show && s.val > 0)
                    .map((s) => {
                      const rawH = (s.val / chartMax) * innerH;
                      const h = Math.max(3, rawH);
                      yCursor -= h;
                      return { ...s, y: yCursor, h };
                    });

                  const totalBar = seriesTotal(d);

                  return (
                    <g
                      key={d.date}
                      className="cstat-bar-group"
                      tabIndex={0}
                      role="button"
                      aria-label={`${bucketLabel(d.date, granularity)}: ${totalBar} kejadian`}
                      onMouseEnter={() => {
                        setActiveIndex(i);
                        setHovered(i);
                      }}
                      onFocus={() => {
                        setActiveIndex(i);
                        setHovered(i);
                      }}
                      onBlur={() => setHovered(null)}
                      onClick={() => setActiveIndex(i)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          setActiveIndex(i);
                          setHovered(i);
                        }
                      }}
                    >
                      <rect
                        x={centerX - slotW / 2}
                        y={padTop}
                        width={slotW}
                        height={innerH}
                        rx="4"
                        className="cstat-bar-hit"
                        data-active={isSel}
                      />
                      {rects.map((r) => (
                        <rect
                          key={r.key}
                          x={x}
                          y={r.y}
                          width={barW}
                          height={r.h}
                          rx="2"
                          className={r.cls}
                        />
                      ))}
                      {label && (
                        <text x={centerX} y={height - 10} textAnchor="middle" className="cstat-axis-text">
                          {label}
                        </text>
                      )}
                    </g>
                  );
                })
              )}
            </svg>
          </div>

          {selected && (
            <div className="cstat-day-readout" aria-live="polite">
              <div className="cstat-readout-date">
                <strong>{bucketLabel(selected.date, granularity)}</strong>
                <span className="technical">{selected.date.slice(0, granularity === "hour" ? 16 : 10).replace("T", " ")}</span>
              </div>
              <div className="cstat-readout-items">
                <span>
                  <i className="cstat-swatch swatch-push" aria-hidden="true" />
                  Push: <strong className="technical">{selected.pushes}</strong>
                </span>
                <span>
                  <i className="cstat-swatch swatch-auto" aria-hidden="true" />
                  Otomatis: <strong className="technical">{selected.auto_approved}</strong>
                </span>
                <span>
                  <i className="cstat-swatch swatch-manual" aria-hidden="true" />
                  Manual/Beli: <strong className="technical">{selected.manual_held + selected.purchase_held}</strong>
                </span>
                <span>
                  <i className="cstat-swatch swatch-fail" aria-hidden="true" />
                  Gagal: <strong className="technical">{selected.failed}</strong>
                </span>
              </div>
            </div>
          )}

          {mode === "bar" && (
            <div className="cstat-legend" role="group" aria-label="Filter seri grafik">
              {SERIES_META.map((s) => (
                <button
                  key={s.key}
                  type="button"
                  className="cstat-legend-btn"
                  aria-pressed={visible[s.key]}
                  onClick={() => toggleSeries(s.key)}
                >
                  <i className={`cstat-swatch ${s.swatchClass}`} aria-hidden="true" />
                  <span>{s.label}</span>
                </button>
              ))}
              <span className="cstat-legend-hint">Klik label untuk sembunyikan/tampilkan seri</span>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function ActivityHeatmapCard({
  heatmapDays,
  activeDays,
}: {
  heatmapDays: StatsSummary["heatmap_days"];
  activeDays: number;
}) {
  const [selectedDay, setSelectedDay] = useState<{ date: string; count: number } | null>(null);
  const maxCount = Math.max(1, ...heatmapDays.map((d) => d.count));

  const levelFor = (count: number): 0 | 1 | 2 | 3 | 4 => {
    if (count <= 0) return 0;
    const ratio = count / maxCount;
    if (ratio <= 0.25) return 1;
    if (ratio <= 0.5) return 2;
    if (ratio <= 0.75) return 3;
    return 4;
  };

  const total30 = heatmapDays.reduce((acc, d) => acc + d.count, 0);

  return (
    <section className="panel cstat-card" aria-labelledby="cstat-heatmap-title">
      <div className="cstat-card-head">
        <div className="section-heading">
          <CalendarDays size={18} aria-hidden="true" />
          <h2 id="cstat-heatmap-title">Peta Aktivitas 30 Hari</h2>
        </div>
        <span className="cstat-caption">
          <strong className="technical">{activeDays}</strong> hari aktif · <strong className="technical">{formatNumber(total30)}</strong> kejadian
        </span>
      </div>

      <div className="cstat-heatmap-grid" role="group" aria-label="Intensitas aktivitas 30 hari terakhir">
        {heatmapDays.map((day) => {
          const level = levelFor(day.count);
          const isSel = selectedDay?.date === day.date;
          return (
            <button
              key={day.date}
              type="button"
              className="cstat-heat-cell"
              data-level={level}
              data-selected={isSel}
              title={`${shortDate(day.date)}: ${day.count} kejadian`}
              aria-label={`${shortDate(day.date)}: ${day.count} kejadian`}
              onMouseEnter={() => setSelectedDay(day)}
              onFocus={() => setSelectedDay(day)}
              onClick={() => setSelectedDay(day)}
            />
          );
        })}
      </div>

      <div className="cstat-heatmap-foot">
        <span className="cstat-caption">
          {selectedDay
            ? `${shortDate(selectedDay.date)} (${selectedDay.date}): ${formatNumber(selectedDay.count)} kejadian`
            : `${shortDate(heatmapDays[0]?.date ?? "")} – ${shortDate(heatmapDays[heatmapDays.length - 1]?.date ?? "")}`}
        </span>
        <div className="cstat-heat-scale" aria-hidden="true">
          <span>Sepi</span>
          <i className="cstat-heat-legend" data-level="0" />
          <i className="cstat-heat-legend" data-level="1" />
          <i className="cstat-heat-legend" data-level="2" />
          <i className="cstat-heat-legend" data-level="3" />
          <i className="cstat-heat-legend" data-level="4" />
          <span>Ramai</span>
        </div>
      </div>
    </section>
  );
}

function ApprovalBreakdownCard({
  data,
  onOpenApprovals,
}: {
  data: StatsSummary;
  onOpenApprovals: () => void;
}) {
  const autoCount = data.totals.auto_approved;
  const manualCount = data.totals.manual_held;
  const purchaseCount = data.totals.purchase_held;
  const totalDecisions = autoCount + manualCount + purchaseCount;

  const pct = (val: number) => (totalDecisions > 0 ? Math.round((val / totalDecisions) * 100) : 0);

  return (
    <section className="panel cstat-card" aria-labelledby="cstat-approval-title">
      <div className="cstat-card-head">
        <div className="section-heading">
          <ShieldCheck size={18} aria-hidden="true" />
          <h2 id="cstat-approval-title">Rincian Persetujuan</h2>
        </div>
        <Button variant="ghost" size="sm" className="cstat-touch-btn" onClick={onOpenApprovals}>
          Lihat <ArrowRight size={14} aria-hidden="true" />
        </Button>
      </div>

      {totalDecisions === 0 ? (
        <p className="cstat-empty-inline">
          Belum ada keputusan persetujuan tercatat dalam {data.granularity === "hour" ? "24 jam" : `${data.range_days} hari`} terakhir.
        </p>
      ) : (
        <>
          <div
            className="cstat-split-bar"
            role="img"
            aria-label={`Otomatis ${autoCount}, manual ${manualCount}, pembelian ${purchaseCount}`}
          >
            {autoCount > 0 && (
              <span className="cstat-seg-fill swatch-auto" style={{ width: `${(autoCount / totalDecisions) * 100}%` }} />
            )}
            {manualCount > 0 && (
              <span className="cstat-seg-fill swatch-manual" style={{ width: `${(manualCount / totalDecisions) * 100}%` }} />
            )}
            {purchaseCount > 0 && (
              <span className="cstat-seg-fill swatch-fail" style={{ width: `${(purchaseCount / totalDecisions) * 100}%` }} />
            )}
          </div>

          <dl className="cstat-breakdown-list">
            <div>
              <dt><i className="cstat-swatch swatch-auto" aria-hidden="true" />Otomatis</dt>
              <dd className="technical">{formatNumber(autoCount)} <span>({pct(autoCount)}%)</span></dd>
            </div>
            <div>
              <dt><i className="cstat-swatch swatch-manual" aria-hidden="true" />Manual (belum terpercaya)</dt>
              <dd className="technical">{formatNumber(manualCount)} <span>({pct(manualCount)}%)</span></dd>
            </div>
            <div>
              <dt><i className="cstat-swatch swatch-fail" aria-hidden="true" />Ditahan (pembelian / checkout)</dt>
              <dd className="technical">{formatNumber(purchaseCount)} <span>({pct(purchaseCount)}%)</span></dd>
            </div>
          </dl>

          {data.avg_auto_approve_ms !== null && (
            <p className="cstat-footnote">
              <Clock3 size={14} aria-hidden="true" />
              Rata-rata waktu persetujuan otomatis: <strong className="technical">{formatNumber(data.avg_auto_approve_ms)} ms</strong>
            </p>
          )}
        </>
      )}

      {data.approval_reasons.length > 0 && (
        <div className="cstat-sublist">
          <h3>Berdasarkan alasan</h3>
          <ul>
            {data.approval_reasons.map((item) => (
              <li key={item.key}>
                <span>{item.label}</span>
                <strong className="technical">{formatNumber(item.count)}</strong>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function TopSourcesCard({ data }: { data: StatsSummary }) {
  const maxCount = Math.max(1, ...data.top_sources.map((s) => s.count));

  return (
    <section className="panel cstat-card" aria-labelledby="cstat-sources-title">
      <div className="cstat-card-head">
        <div className="section-heading">
          <Globe size={18} aria-hidden="true" />
          <h2 id="cstat-sources-title">Situs & Platform Paling Sering</h2>
        </div>
      </div>

      {data.top_sources.length === 0 ? (
        <p className="cstat-empty-inline">
          Belum ada catatan situs atau konektor di log persetujuan untuk rentang ini.
        </p>
      ) : (
        <>
          <ul className="cstat-source-list">
            {data.top_sources.map((src) => (
              <li key={src.name}>
                <div className="cstat-source-row">
                  <span className="technical">{src.name}</span>
                  <strong className="technical">{formatNumber(src.count)}</strong>
                </div>
                <div className="cstat-source-track" aria-hidden="true">
                  <span style={{ width: `${(src.count / maxCount) * 100}%` }} />
                </div>
              </li>
            ))}
          </ul>
          <p className="cstat-caption">
            Dihitung dari metadata dan deskripsi log persetujuan pada rentang terpilih.
          </p>
        </>
      )}

      <div className="cstat-sublist">
        <h3>Aturan situs terpercaya aktif</h3>
        {data.trusted_sites_configured.length === 0 ? (
          <p className="cstat-empty-inline">Tidak ada situs terpercaya dikonfigurasi.</p>
        ) : (
          <div className="cstat-chip-list">
            {data.trusted_sites_configured.map((site) => (
              <span key={site} className="cstat-chip technical">{site}</span>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

function ServiceStatusCard({
  status,
  onOpenSettings,
}: {
  status?: Status;
  onOpenSettings: () => void;
}) {
  if (!status) {
    return (
      <section className="panel cstat-card" aria-labelledby="cstat-service-title">
        <div className="section-heading">
          <Server size={18} aria-hidden="true" />
          <h2 id="cstat-service-title">Status Layanan</h2>
        </div>
        <p className="cstat-empty-inline">Sedang memuat status layanan…</p>
      </section>
    );
  }

  const imConnected = status.channels.filter((c) => c.enabled && c.connected && imChannels.includes(c.channel as typeof imChannels[number])).length;
  const imEnabled = status.channels.filter((c) => c.enabled && imChannels.includes(c.channel as typeof imChannels[number])).length;

  return (
    <section className="panel cstat-card" aria-labelledby="cstat-service-title">
      <div className="cstat-card-head">
        <div className="section-heading">
          <Server size={18} aria-hidden="true" />
          <h2 id="cstat-service-title">Status Layanan</h2>
        </div>
        <Button variant="ghost" size="sm" className="cstat-touch-btn" onClick={onOpenSettings}>
          Pengaturan
        </Button>
      </div>
      <dl className="cstat-status-list">
        <div>
          <dt>Gateway Muse</dt>
          <dd>
            <Badge tone={status.gateway.connected ? "success" : "danger"}>
              {status.gateway.connected ? "Terhubung" : "Terputus"}
            </Badge>
          </dd>
        </div>
        <div>
          <dt>Autentikasi</dt>
          <dd>
            <Badge tone={status.gateway.authenticated ? "success" : "warning"}>
              {status.gateway.authenticated ? "Terverifikasi" : "Perlu cek"}
            </Badge>
          </dd>
        </div>
        <div>
          <dt>Kanal IM aktif</dt>
          <dd className="technical">{imConnected} / {imEnabled}</dd>
        </div>
        <div>
          <dt>Persetujuan menunggu</dt>
          <dd className="technical">{status.pending_approvals_count ?? "—"}</dd>
        </div>
        <div>
          <dt>Mode persetujuan</dt>
          <dd>
            <Badge tone={status.yolo_mode ? "warning" : "neutral"}>
              {status.yolo_mode ? "YOLO Aktif" : "Aturan Manual"}
            </Badge>
          </dd>
        </div>
        <div>
          <dt>FFmpeg</dt>
          <dd>{status.media.ffmpeg_available ? "Tersedia" : "Belum siap"}</dd>
        </div>
        <div>
          <dt>Proxy</dt>
          <dd>{status.proxy?.enabled ?? status.proxy_configured ? "Aktif" : "Langsung"}</dd>
        </div>
      </dl>
    </section>
  );
}

function RecentActivityCard({
  items,
  onOpenActivity,
}: {
  items: StatsSummary["recent_activities"];
  onOpenActivity: () => void;
}) {
  const [filter, setFilter] = useState<ActivityFilter>("all");

  const filtered = useMemo(() => {
    const list = items.filter((item) => {
      if (filter === "all") return true;
      if (filter === "error") return item.level === "error";
      return item.kind === filter;
    });
    return list.slice(0, 10);
  }, [items, filter]);

  const filters: Array<{ id: ActivityFilter; label: string }> = [
    { id: "all", label: "Semua" },
    { id: "approval", label: "Persetujuan" },
    { id: "push", label: "Push" },
    { id: "error", label: "Error" },
  ];

  return (
    <section className="panel cstat-card" aria-labelledby="cstat-recent-title">
      <div className="cstat-card-head">
        <div className="section-heading">
          <Activity size={18} aria-hidden="true" />
          <h2 id="cstat-recent-title">Aktivitas Terakhir</h2>
        </div>
        <Button variant="ghost" size="sm" className="cstat-touch-btn" onClick={onOpenActivity}>
          Semua log <ArrowRight size={14} aria-hidden="true" />
        </Button>
      </div>

      <div className="cstat-filter-pills" role="group" aria-label="Filter aktivitas terakhir">
        {filters.map((f) => (
          <button
            key={f.id}
            type="button"
            className="cstat-pill-btn"
            aria-pressed={filter === f.id}
            onClick={() => setFilter(f.id)}
          >
            {f.label}
          </button>
        ))}
      </div>

      {filtered.length === 0 ? (
        <p className="cstat-empty-inline">
          Tidak ada aktivitas untuk filter <strong>{filters.find((f) => f.id === filter)?.label}</strong>.
        </p>
      ) : (
        <ul className="cstat-activity-list">
          {filtered.map((item) => {
            const { notice, text } = cleanActivityDetail(item.detail);
            const rel = relativeTime(item.created_at);
            return (
              <li key={item.id} className="cstat-activity-row">
                <div className="cstat-activity-meta">
                  <div className="cstat-activity-badges">
                    <Badge tone={levelTone(item.level)}>{kindLabel(item.kind)}</Badge>
                    {notice && <span className="cstat-inline-note">{notice}</span>}
                  </div>
                  <div className="cstat-activity-time">
                    {rel && <span>{rel}</span>}
                    <time dateTime={item.created_at} title={stampLabel(item.created_at)}>
                      {timeLabel(item.created_at)}
                    </time>
                  </div>
                </div>
                <div className="cstat-activity-body">
                  <strong>{item.title}</strong>
                  {text && <p>{text}</p>}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

export function StatsPage({
  api,
  status,
  go,
}: {
  api: ConsoleApi;
  status: Resource<Status>;
  go: (page: NavTarget) => void;
}) {
  const [range, setRange] = useState<RangeDays>(7);
  const [chartMode, setChartMode] = useState<ChartMode>("bar");

  const loadStats = useCallback(
    (signal: AbortSignal) => api.statsSummary(range, signal),
    [api, range],
  );
  const stats = useResource(loadStats);
  const data = stats.data;

  const autoCount = data?.totals.auto_approved ?? 0;
  const manualTotal = (data?.totals.manual_held ?? 0) + (data?.totals.purchase_held ?? 0);
  const decisionTotal = autoCount + manualTotal;
  const autoPct = decisionTotal > 0 ? Math.round((autoCount / decisionTotal) * 100) : null;
  const totalConversations = (data?.totals.conversations_bound ?? 0) + (data?.totals.group_chats ?? 0);
  const prev = data?.previous_period ?? null;
  const rangeMeta = RANGES.find((r) => r.value === range) ?? RANGES[1];

  return (
    <div className="page cstat-page">
      <PageHeading title="Statistik">
        <div className="cstat-range-switch" role="group" aria-label="Pilih rentang waktu">
          {RANGES.map((r) => (
            <button
              key={r.value}
              type="button"
              className="cstat-seg-btn"
              aria-pressed={range === r.value}
              onClick={() => setRange(r.value)}
            >
              {r.label}
            </button>
          ))}
        </div>
        {data && (
          <div className="cstat-export-group">
            <Button
              variant="outline"
              size="sm"
              className="action-button cstat-touch-btn"
              onClick={() => exportStatsCsv(data)}
            >
              <Download size={14} aria-hidden="true" />
              CSV
            </Button>
            <Button
              variant="outline"
              size="sm"
              className="action-button cstat-touch-btn"
              onClick={() => exportStatsJson(data)}
            >
              <Download size={14} aria-hidden="true" />
              JSON
            </Button>
          </div>
        )}
        <Button
          variant="outline"
          size="sm"
          className="action-button cstat-touch-btn"
          disabled={stats.loading}
          onClick={() => {
            void stats.refresh();
            void status.refresh();
          }}
        >
          <RefreshCw size={15} className={stats.loading ? "motion-safe:animate-spin" : ""} aria-hidden="true" />
          Muat ulang
        </Button>
      </PageHeading>

      {!!stats.error && (
        <Trouble retry={() => void stats.refresh()}>
          {errorText(stats.error, "Gagal membaca statistik dari basis data.")}
        </Trouble>
      )}
      {!data && stats.loading && <Busy>Menghitung statistik dari data lokal…</Busy>}

      {data && (
        <>
          <p className="cstat-intro">
            Ringkasan pemakaian nyata dari <code>data/muse_connect.db</code> untuk{" "}
            <strong>{rangeMeta.desc}</strong> (zona waktu {data.timezone}).
            {data.earliest_event_at && (
              <>
                {" "}Log paling awal tercatat{" "}
                <time dateTime={data.earliest_event_at} title={stampLabel(data.earliest_event_at)}>
                  {shortDate(data.earliest_event_at)}
                </time>.
              </>
            )}
          </p>

          <section className="cstat-kpi-grid" aria-label="Ringkasan angka utama">
            <MetricCard
              label="Total pesan / push"
              value={formatNumber(data.totals.pushes)}
              delta={formatDelta(data.totals.pushes, prev?.pushes)}
              sub={`${formatNumber(data.totals.handled_events)} event ditangani (${formatNumber(data.totals.handled_events_all_time)} total)`}
              icon={MessageSquare}
            />
            <MetricCard
              label="Percakapan tersimpan"
              value={formatNumber(totalConversations)}
              sub={`${formatNumber(data.totals.conversations_bound)} sesi terikat · ${formatNumber(data.totals.group_chats)} grup`}
              icon={Activity}
              action={
                totalConversations === 0
                  ? { label: "Buka Chat", onClick: () => go("chat") }
                  : undefined
              }
            />
            <MetricCard
              label="Persetujuan otomatis"
              value={formatNumber(autoCount)}
              delta={formatDelta(autoCount, prev?.auto_approved)}
              sub={
                autoPct !== null
                  ? `${autoPct}% dari ${formatNumber(decisionTotal)} keputusan${data.avg_auto_approve_ms !== null ? ` · rata-rata ${formatNumber(data.avg_auto_approve_ms)} ms` : ""}`
                  : "Belum ada keputusan di rentang ini"
              }
              icon={CheckCircle2}
              tone={autoCount > 0 ? "success" : "default"}
            />
            <MetricCard
              label="Manual & pembelian"
              value={formatNumber(manualTotal)}
              delta={formatDelta(manualTotal, prev ? prev.manual_held + prev.purchase_held : undefined)}
              sub={`${formatNumber(data.totals.manual_held)} manual · ${formatNumber(data.totals.purchase_held)} ditahan checkout`}
              icon={AlertCircle}
              tone={manualTotal > 0 ? "warning" : "default"}
            />
          </section>

          <section className="panel cstat-card cstat-trend-card" aria-labelledby="cstat-trend-title">
            <div className="cstat-card-head">
              <div className="section-heading">
                <TrendingUp size={18} aria-hidden="true" />
                <h2 id="cstat-trend-title">
                  Tren Aktivitas {data.granularity === "hour" ? "Per Jam" : "Harian"}
                </h2>
              </div>
              <div className="cstat-mode-switch" role="group" aria-label="Jenis grafik">
                <button
                  type="button"
                  className="cstat-seg-btn"
                  aria-pressed={chartMode === "bar"}
                  onClick={() => setChartMode("bar")}
                >
                  Batang
                </button>
                <button
                  type="button"
                  className="cstat-seg-btn"
                  aria-pressed={chartMode === "line"}
                  onClick={() => setChartMode("line")}
                >
                  Garis
                </button>
              </div>
            </div>
            <TrendChart
              days={data.days}
              range={range}
              granularity={data.granularity}
              mode={chartMode}
            />
            <div className="cstat-trend-foot">
              <span>Total kejadian rentang ini: <strong className="technical">{formatNumber(data.totals.total_events)}</strong></span>
              <span>Seluruh riwayat DB: <strong className="technical">{formatNumber(data.totals.all_time_events)}</strong></span>
              <span>Peringatan: <strong className="technical">{formatNumber(data.totals.warnings)}</strong></span>
              <span>Error: <strong className="technical">{formatNumber(data.totals.errors)}</strong></span>
            </div>
          </section>

          <ActivityHeatmapCard heatmapDays={data.heatmap_days} activeDays={data.active_days} />

          <div className="cstat-grid-two">
            <ApprovalBreakdownCard data={data} onOpenApprovals={() => go("approvals")} />
            <TopSourcesCard data={data} />
          </div>

          <div className="cstat-grid-two cstat-grid-asymmetric">
            <RecentActivityCard items={data.recent_activities} onOpenActivity={() => go("activity")} />
            <ServiceStatusCard status={status.data} onOpenSettings={() => go("settings")} />
          </div>
        </>
      )}
    </div>
  );
}
