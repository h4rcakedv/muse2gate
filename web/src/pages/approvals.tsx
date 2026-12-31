import { useRef, useState } from "react";
import { Activity, CircleCheck, RefreshCw, ShieldCheck, Zap } from "lucide-react";
import { ApprovalCard, type ApprovalCardStatus } from "@/components/agents/approval-card";
import { Button } from "@/components/motion/button/base";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/motion/tabs";
import { Badge, Busy, EmptyState, PageHeading, Trouble, type Notify } from "@/components/console/primitives";
import { ApprovalRuleTester } from "@/components/console/dashboard-extras";
import type { Resource } from "@/hooks/use-resource";
import { ApiError, errorText, type ConsoleApi } from "@/lib/api";
import type { ActivityEvent, ApprovalChoice, ApprovalRequest } from "@/lib/contracts";
import { stampLabel } from "@/lib/presentation";
import { m2t } from "@/lib/language";


const statuses = {
  pending: "pending", approved: "approved", denied: "rejected", expired: "expired",
} as const satisfies Record<ApprovalRequest["status"], ApprovalCardStatus>;
const categories: Record<string, string> = { action: m2t("operations"), tool: m2t("tools"), email: m2t("email"), permission: m2t("permissions"), mock: m2t("simulation") };
const labels = { inputRequired: m2t("pending2"), submitting: m2t("submitting2"), approved: m2t("approved"), rejected: m2t("rejected"), expired: m2t("expired") };
const filters = [
  { id: "all", name: m2t("all") }, { id: "pending", name: m2t("pending2") }, { id: "done", name: m2t("processed") },
] as const;
type ApprovalFilter = typeof filters[number]["id"];

const defaultChoices: ApprovalChoice[] = [
  { id: "approve", label: m2t("approve"), style: "primary" }, { id: "deny", label: m2t("reject"), style: "danger" },
];

function choiceLabel(choice: ApprovalChoice) {
  if (/^approve$/i.test(choice.label)) return m2t("approve");
  if (/^deny$|^reject$/i.test(choice.label)) return m2t("reject");
  return choice.label;
}

export function ApprovalsPage({ approvals, api, notify, onDecided, yoloMode, events, readFailures, showLogs, onModeChange }: {
  approvals: Resource<ApprovalRequest[]>;
  api: ConsoleApi;
  notify: Notify;
  yoloMode: boolean;
  readFailures: number;
  events: ActivityEvent[];
  showLogs: () => void;
  onModeChange: (enabled: boolean) => void;
  onDecided: (saved: ApprovalRequest) => void;
}) {
  const [filter, setFilter] = useState<ApprovalFilter>("all");
  const [processing, setProcessing] = useState<Record<string, string>>({});
  const [togglingYolo, setTogglingYolo] = useState(false);
  const locked = useRef(new Set<string>());
  const yoloEnabled = yoloMode;
  const automated = events.filter((event) => event.kind === "approval" && event.metadata?.code?.startsWith("YOLO_")).slice(0, 20);
  const entries = approvals.data ?? [];
  const pending = entries.filter(({ status }) => status === "pending").length;
  const shown = entries
    .filter(({ status }) => filter === "all" || (status === "pending") === (filter === "pending"))
    .sort((a, b) => Number(b.status === "pending") - Number(a.status === "pending")
      || Date.parse(b.created_at) - Date.parse(a.created_at));

  async function decide(approval: ApprovalRequest, choice: ApprovalChoice) {
    const id = approval.approval_id;
    if (locked.current.has(id)) return;
    locked.current.add(id);
    setProcessing((current) => ({ ...current, [id]: choice.id }));
    try {
      const { approval: saved } = await api.decide(id, choice.id);
      onDecided(saved);
      notify({
        title: saved.status === "approved" ? m2t("approvalHasBeenGranted") : saved.status === "denied" ? m2t("theApplicationHasBeenDenied") : m2t("theDecisionHasBeenSubmitted"),
        description: saved.title,
        status: "success",
      });
    } catch (error) {
      notify({ title: m2t("failedToSubmitTheDecision"), description: errorText(error), status: "error" });
      if (error instanceof ApiError && [404, 409].includes(error.status)) void approvals.refresh();
    } finally {
      locked.current.delete(id);
      setProcessing((current) => {
        const next = { ...current };
        delete next[id];
        return next;
      });
    }
  }

  async function toggleYolo() {
    if (togglingYolo) return;
    const next = !yoloEnabled;
    setTogglingYolo(true);
    try {
      await api.accountAction(api.accountId, "yolo", { enabled: next });
      onModeChange(next);
      notify({
        title: next ? m2t("yoloAutomaticApprovalIsNowEnabled") : m2t("yoloAutomaticApprovalHasBeenDisabled"),
        description: next ? m2t("allApprovalRequestsForTheCurrent") : m2t("manualApprovalHasBeenReinstatedFor"),
        status: "success",
      });
      setFilter("all");
    } catch (error) {
      notify({ title: m2t("failedToSwitchToYOLOMode"), description: errorText(error), status: "error" });
    } finally {
      setTogglingYolo(false);
    }
  }

  return (
    <div className="page approvals-page">
      <PageHeading title={m2t("approvals")}>
        {yoloEnabled && <Badge tone="warning">{m2t("yoloIsNowEnabled")}</Badge>}
        <Button variant={yoloEnabled ? "primary" : "outline"} size="sm" className="action-button"
          onClick={() => void toggleYolo()} disabled={togglingYolo} aria-pressed={yoloEnabled}>
          <Zap size={15} aria-hidden="true" />{yoloEnabled ? m2t("turnOffYOLO") : m2t("enableYOLO")}
        </Button>
        {yoloEnabled ? <Button variant="outline" size="sm" className="action-button" onClick={showLogs}>
          <Activity size={15} />{m2t("viewLogs")}
        </Button> : <Button variant="outline" size="sm" className="action-button" onClick={() => void approvals.refresh()} disabled={approvals.loading}>
          <RefreshCw size={15} className={approvals.loading ? "motion-safe:animate-spin" : ""} />{m2t("refresh")}
        </Button>}
      </PageHeading>
      <ApprovalRuleTester api={api} notify={notify} />
      {yoloEnabled ? <>
        {readFailures > 0 && <div className="approval-retrying" role="status">
          <RefreshCw size={16} />{m2t("theApprovalServiceHasNotYet")}
        </div>}
        {automated.length ? <section className="panel auto-approvals">
          <h2>{m2t("recentAutomaticApprovals")}</h2>
          {automated.map((event) => <article key={event.id}>
            <div><strong>{event.title}</strong>{event.detail && <p>{event.detail}</p>}</div>
            <time dateTime={event.created_at}>{stampLabel(event.created_at)}</time>
          </article>)}
        </section> : !readFailures && <EmptyState icon={<ShieldCheck size={23} />} title={m2t("noAutomaticApprovalRecordsAtThis")} />}
      </> : <Tabs value={filter} onValueChange={setFilter} variant="segment" className="view-tabs">
        <TabsList aria-label={m2t("approvalStatus")} wrapperClassName="filter-tabs">
          {filters.map(({ id, name }) => <TabsTrigger value={id} key={id}>
            {name}{id === "pending" && approvals.data ? <span className="filter-count">{pending}</span> : null}
          </TabsTrigger>)}
        </TabsList>
        <TabsContent value={filter} className="tab-body">
          {!!approvals.error && <Trouble retry={() => void approvals.refresh()}>{errorText(approvals.error, m2t("failedToReadTheApproval"))}</Trouble>}
          {!approvals.data && approvals.loading && <Busy>{m2t("loadingApproval")}</Busy>}
          {!approvals.error && approvals.data && !shown.length && <EmptyState icon={filter === "done" ? <ShieldCheck size={23} /> : <CircleCheck size={23} />}
            title={filter === "done" ? m2t("noApprovalsHaveBeenProcessedYet") : filter === "pending" ? m2t("noPendingApprovals") : m2t("noApprovalRequestsAtThisTime")} />}
          <div className="approval-list">
            {shown.map((approval) => {
              const selected = processing[approval.approval_id];
              const busy = selected !== undefined;
              const choices = approval.choices.length ? approval.choices : defaultChoices;
              return (
                <ApprovalCard key={approval.approval_id} className="approval-panel"
                  title={approval.title} description={approval.description} status={busy ? "submitting" : statuses[approval.status]}
                  labels={labels} metadata={
                    <div className="approval-meta">
                      <span>{categories[approval.category] ?? approval.category}</span>
                      <time dateTime={approval.created_at}>{stampLabel(approval.created_at)}</time>
                    </div>
                  } result={approval.description || <></>}
                  decisionActions={<div className="approval-actions">
                    {choices.map((choice) => (
                      <Button key={choice.id} size="sm" className="action-button"
                        variant={choice.style === "primary" ? "primary" : "outline"}
                        data-danger={choice.style === "danger" || undefined}
                        disabled={busy || !!approvals.error || togglingYolo} onClick={() => void decide(approval, choice)}>
                        {selected === choice.id ? m2t("submitting3") : choiceLabel(choice)}
                      </Button>
                    ))}
                  </div>} />
              );
            })}
          </div>
        </TabsContent>
      </Tabs>}
    </div>
  );
}
