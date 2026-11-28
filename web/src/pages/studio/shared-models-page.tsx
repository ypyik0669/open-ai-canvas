import { useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Input, Modal, Pagination, Select, Spin, Tabs } from "antd";
import { ArrowUpRight, RefreshCw, Search } from "lucide-react";
import { PageHeader, WorkspacePage } from "@/components/layout/workspace-page";
import { modelsFrom, studio, type CloudRun, type Provider, type StudioModel, type StudioSkill } from "@/services/api/studio";
import { useUserStore } from "@/stores/use-user-store";
import "./studio.css";

const vendors: Record<Provider, string> = { libtv: "LibTV", relay: "名创 Al" };
const kinds: Record<string, string> = { chat: "文字", text: "文字", scriptText: "剧本", scriptImage: "剧本图片", image: "图片", video: "视频", audio: "音频", agent: "文字 Agent" };
const kindName = (kind: string) => kinds[kind] || kind;
const options = (values: string[]) => values.map((value) => ({ value, label: value }));
const date = (value?: number | string | null) => (value ? new Date(value).toLocaleString("zh-CN", { hour12: false }) : "尚无记录");
type Target = { source: Provider; id: string; name: string; kind: string; parent?: string; skill?: StudioSkill };
const agent: Target = { source: "libtv", id: "", name: "LibTV 文字 Agent", kind: "agent" };
function Outside({ href, label }: { href: string; label: string }) {
    return (
        <a href={href} target="_blank" rel="noopener noreferrer">
            {label} <ArrowUpRight size={12} style={{ display: "inline" }} />
        </a>
    );
}

function ModelDetails({ model, scope, onCompose, onClose }: { model: StudioModel; scope: string; onCompose: () => void; onClose: () => void }) {
    const navigate = useNavigate();
    const detail = useQuery({ queryKey: ["studio", scope, "model", model.source, model.id], queryFn: ({ signal }) => studio.detail(model.source, model.id, signal), staleTime: 300_000, retry: false });
    return (
        <Modal open title={model.name} footer={null} onCancel={onClose} width={650}>
            <div className="studio-stack studio-modal">
                <small>
                    {vendors[model.source]} · {kindName(model.kind)} · {model.id}
                </small>
                {model.description && <p className="studio-copy">{model.description}</p>}
                <div className="studio-actions">
                    {model.ready && model.source === "relay" && model.kind === "chat" ? (
                        <Button type="primary" onClick={() => navigate("/director?model=" + encodeURIComponent(model.id))}>
                            用于长简报导演
                        </Button>
                    ) : model.ready && ["image", "audio", "video"].includes(model.kind) ? (
                        <Button onClick={onCompose}>填写生成需求</Button>
                    ) : (
                        <span>此模型提供官方参数查阅。</span>
                    )}
                </div>
                {detail.isLoading ? (
                    <Spin />
                ) : detail.error ? (
                    <Alert type="warning" title={detail.error.message} action={<Button onClick={() => void detail.refetch()}>重试</Button>} />
                ) : (
                    <details>
                        <summary>官方模型参数</summary>
                        <pre className="studio-code">{JSON.stringify(detail.data, null, 2)}</pre>
                    </details>
                )}
            </div>
        </Modal>
    );
}
export function RunComposer({ target, scope, onClose, onSubmitted, initialPrompt = "" }: { initialPrompt?: string; target: Target; scope: string; onClose: () => void; onSubmitted: (run: CloudRun) => void }) {
    const [prompt, setPrompt] = useState(initialPrompt);
    const [params, setParams] = useState<Record<string, unknown>>({});
    const request = useRef({ signature: "", id: "" });
    const controls = useQuery({ queryKey: ["studio", scope, "controls", target.source, target.id], queryFn: ({ signal }) => studio.controls(target.source, target.id, signal), enabled: target.kind !== "agent", retry: false });
    const send = useMutation({
        mutationFn: () => {
            const body = { source: target.source, model: target.id, kind: target.kind, parent: target.parent || "", skill: target.skill?.selection, prompt: prompt.trim(), params };
            const signature = JSON.stringify(body);
            if (request.current.signature !== signature) request.current = { signature, id: crypto.randomUUID() };
            return studio.submit({ ...body, requestId: request.current.id });
        },
        onSuccess: onSubmitted,
    });
    return (
        <Modal open title={target.name} onCancel={() => !send.isPending && onClose()} footer={null} closable={!send.isPending} mask={{ closable: !send.isPending }}>
            <form
                className="studio-stack studio-modal"
                onSubmit={(e) => {
                    e.preventDefault();
                    if (prompt.trim() && !send.isPending) send.mutate();
                }}
            >
                <p className="studio-copy">{target.kind === "agent" ? "仅提交文字规划，按每轮用量扣取 LibTV 共享积分。" : `本次提交会创建${kindName(target.kind)}任务，由${vendors[target.source]}共享账户结算。`}</p>
                {target.parent && <small>继续已有 Agent 会话</small>}
                {target.skill && <small>已选技能 · {target.skill.name || target.skill.title}</small>}
                {controls.isFetching && <Spin />}
                {controls.error && <Alert type="error" title={controls.error.message} action={<Button onClick={() => void controls.refetch()}>重试参数</Button>} />}
                {Object.entries(controls.data || {}).map(([k, s]) => (
                    <label key={k}>
                        {s.label}
                        <Select
                            aria-label={s.label}
                            allowClear
                            placeholder="官方默认"
                            disabled={send.isPending}
                            value={k in params ? JSON.stringify(params[k]) : undefined}
                            options={s.choices.map((v) => ({ value: JSON.stringify(v), label: String(v) }))}
                            onChange={(v) =>
                                setParams((old) => {
                                    const next = { ...old };
                                    if (v !== undefined) next[k] = JSON.parse(v);
                                    else delete next[k];
                                    return next;
                                })
                            }
                        />
                    </label>
                ))}
                <label>
                    需求
                    <Input.TextArea required rows={6} maxLength={60000} showCount value={prompt} readOnly={send.isPending} onChange={(e) => setPrompt(e.target.value)} />
                </label>
                {send.error && <Alert type="error" title={send.error.message} />}
                <Button type="primary" htmlType="submit" disabled={!prompt.trim() || controls.isFetching || !!controls.error} loading={send.isPending}>
                    确认使用共享积分并提交
                </Button>
            </form>
        </Modal>
    );
}
function Skills({ scope, onUse }: { scope: string; onUse: (s: StudioSkill) => void }) {
    const [vendor, setVendor] = useState<Provider>("libtv");
    const [draft, setDraft] = useState("");
    const [submitted, setSubmitted] = useState<{ vendor: Provider; q: string } | null>(null);
    const lookup = useQuery({ queryKey: ["studio", scope, "official-skills", submitted?.vendor, submitted?.q], queryFn: ({ signal }) => studio.skills(submitted!.vendor, submitted!.q, signal), enabled: !!submitted, retry: false });
    const rows = lookup.data?.candidates || lookup.data?.skills || [];
    return (
        <div className="studio-stack">
            <form
                className="studio-actions"
                onSubmit={(e) => {
                    e.preventDefault();
                    const next = { vendor, q: draft.trim() };
                    if (submitted?.q === next.q && submitted.vendor === vendor) void lookup.refetch();
                    else setSubmitted(next);
                }}
            >
                <Select
                    aria-label="官方技能来源"
                    value={vendor}
                    onChange={setVendor}
                    options={[
                        { value: "libtv", label: "LibTV 公开技能" },
                        { value: "relay", label: "名创收藏与自建技能" },
                    ]}
                />
                <Input style={{ maxWidth: 320 }} aria-label="技能搜索词" placeholder="搜索技能或描述任务" value={draft} onChange={(e) => setDraft(e.target.value)} />
                <Button htmlType="submit" loading={lookup.isFetching}>
                    搜索技能
                </Button>
            </form>
            {lookup.error && <Alert title={lookup.error.message} type="error" />}
            {lookup.data && (
                <>
                    <small>
                        {vendors[submitted!.vendor]} · {rows.length} 项{lookup.data.stale ? " · 最近成功记录" : ""}
                    </small>
                    {rows.map((s, i) => (
                        <article key={s.selection?.skillRefId || i} className="studio-panel studio-stack">
                            <div className="studio-row">
                                <h3>{s.name || s.title}</h3>
                                {submitted?.vendor === "libtv" && s.selection && <Button onClick={() => onUse(s)}>使用此技能</Button>}
                            </div>
                            <p className="studio-copy">{s.description}</p>
                        </article>
                    ))}
                    {!rows.length && <p>没有匹配的技能。</p>}
                </>
            )}
        </div>
    );
}
function Runs({ scope, onContinue }: { scope: string; onContinue: (id: string) => void }) {
    const cache = useQueryClient();
    const key = ["studio", scope, "runs"];
    const runs = useQuery({ queryKey: key, queryFn: ({ signal }) => studio.runs(signal) });
    const refresh = useMutation({ mutationFn: studio.refreshRun, onSuccess: (r) => cache.setQueryData<CloudRun[]>(key, (old) => old?.map((row) => (r.id === row.id ? r : row))) });
    return (
        <div className="studio-stack">
            {(runs.error || refresh.error) && <Alert title={(runs.error || refresh.error)?.message} type="error" />}
            {runs.isLoading ? (
                <Spin />
            ) : runs.data?.length ? (
                runs.data.map((r) => (
                    <article key={r.id} className="studio-panel studio-stack">
                        <div className="studio-row">
                            <h3>
                                {vendors[r.source]} · {r.model || "文字 Agent"}
                            </h3>
                            <small>
                                {r.state} · {date(r.created * 1000)}
                            </small>
                        </div>
                        {r.reply && <p className="studio-copy">{r.reply}</p>}
                        <div className="studio-links studio-actions">
                            {r.outputs
                                .filter((u) => /^https?:\/\//i.test(u))
                                .map((url, i) => (
                                    <Outside key={url} href={url} label={"打开结果 " + (i + 1)} />
                                ))}
                        </div>
                        <div className="studio-actions">
                            <Button loading={refresh.isPending && refresh.variables === r.id} onClick={() => refresh.mutate(r.id)}>
                                查看进度
                            </Button>
                            {r.kind === "agent" && <Button onClick={() => onContinue(r.id)}>继续对话</Button>}
                        </div>
                    </article>
                ))
            ) : (
                !runs.error && <p>还没有从这里提交的任务。</p>
            )}
        </div>
    );
}
export default function SharedModelsPage() {
    const scope = useUserStore((s) => s.user?.id) || "";
    const cache = useQueryClient();
    const [params] = useSearchParams();
    const [tab, setTab] = useState(params.get("tab") === "runs" ? "runs" : "models");
    const [search, setSearch] = useState("");
    const [vendor, setVendor] = useState("");
    const [kind, setKind] = useState("");
    const [page, setPage] = useState(1);
    const [model, setModel] = useState<StudioModel | null>(null),
        [target, setTarget] = useState<Target | null>(null);
    const overview = useQuery({ queryKey: ["studio", scope, "accounts"], queryFn: ({ signal }) => studio.accounts(signal), staleTime: 45_000, retry: false });
    const d = overview.data,
        models = modelsFrom(d),
        q = search.trim().toLowerCase(),
        filtered = models.filter((m) => (!vendor || vendor === m.source) && (!kind || kind === kindName(m.kind)) && (!q || (m.name + " " + m.id).toLowerCase().includes(q)));
    const pageSize = 24,
        current = Math.min(page, Math.max(1, Math.ceil(filtered.length / pageSize)));
    const lib = d?.libtv.value,
        relay = d?.relay.value;
    const open = (t: Target) => {
        setModel(null);
        setTarget(t);
    };
    return (
        <WorkspacePage className="studio-page">
            <PageHeader
                title="共享模型与积分"
                description="工作室成员使用已绑定的服务商账户，提交记录按成员保存。"
                actions={
                    <Button icon={<RefreshCw size={15} />} loading={overview.isFetching} onClick={() => void overview.refetch()}>
                        刷新账户
                    </Button>
                }
            />
            <div className="studio-stack">
                {overview.error && <Alert type="error" title={overview.error.message} />}
                <div className="studio-columns">
                    <article className="studio-panel studio-wallet studio-stack">
                        <h2>LibTV{lib?.suffix ? " · 尾号 " + lib.suffix : ""}</h2>
                        <strong>
                            {lib?.balance?.toLocaleString() ?? "—"}
                            <small>积分</small>
                        </strong>
                        <small>
                            官网余额快照 · {date(lib?.observedAt)}
                            {d?.libtv.stale ? " · 绑定状态待刷新" : ""}
                        </small>
                        <div className="studio-links studio-actions">
                            <Outside href="https://www.liblib.tv/" label="官网余额与充值" />
                            <Outside href="https://www.liblib.tv/skill" label="官方技能" />
                        </div>
                    </article>
                    <article className="studio-panel studio-wallet studio-stack">
                        <h2>名创 Al</h2>
                        <strong>
                            {relay?.balance ?? "—"}
                            <small>可用积分</small>
                        </strong>
                        <small>
                            {d?.relay.stale ? "最近成功记录" : "官方接口"} · {date(d?.relay.at && d.relay.at * 1000)}
                        </small>
                        <div className="studio-links studio-actions">
                            <Outside href="https://k.token6688.com/zh-CN/console" label="官网充值" />
                            <Outside href="https://k.token6688.com/zh-CN/console/ledger" label="账单" />
                            <Outside href="https://k.token6688.com/zh-CN/agents/chat" label="官方 Agent" />
                        </div>
                    </article>
                </div>
                <section className="studio-panel studio-stack">
                    <Tabs
                        activeKey={tab}
                        onChange={setTab}
                        items={[
                            { key: "models", label: "模型目录" },
                            { key: "skills", label: "官方技能" },
                            { key: "agent", label: "LibTV 文字 Agent" },
                            { key: "runs", label: "我的提交" },
                        ]}
                    />
                    {tab === "models" && (
                        <>
                            <div className="studio-actions">
                                <Input
                                    aria-label="搜索模型"
                                    prefix={<Search size={14} />}
                                    allowClear
                                    style={{ maxWidth: 340 }}
                                    placeholder="搜索模型名称或 ID"
                                    value={search}
                                    onChange={(e) => {
                                        setSearch(e.target.value);
                                        setPage(1);
                                    }}
                                />
                                <Select
                                    aria-label="模型来源"
                                    value={vendor}
                                    onChange={(v) => {
                                        setVendor(v);
                                        setPage(1);
                                    }}
                                    options={[
                                        { value: "", label: "全部服务商" },
                                        { value: "libtv", label: "LibTV" },
                                        { value: "relay", label: "名创 Al" },
                                    ]}
                                />
                                <Select
                                    aria-label="模型类型"
                                    value={kind}
                                    onChange={(v) => {
                                        setKind(v);
                                        setPage(1);
                                    }}
                                    options={[{ value: "", label: "全部类型" }, ...options([...new Set(models.map((m) => kindName(m.kind)))])]}
                                />
                            </div>
                            {overview.isLoading ? (
                                <Spin />
                            ) : (
                                <>
                                    <small role="status">
                                        {filtered.length} 个模型{d?.libModels.stale || d?.relayModels.stale ? " · 部分目录为最近成功记录" : ""}
                                    </small>
                                    <div className="studio-model-grid">
                                        {filtered.slice((current - 1) * pageSize, current * pageSize).map((m) => (
                                            <button key={m.source + m.id} className="studio-model studio-panel" onClick={() => setModel(m)}>
                                                <small>
                                                    {vendors[m.source]} · {kindName(m.kind)}
                                                </small>
                                                <strong>{m.name}</strong>
                                                <small>{m.id}</small>
                                            </button>
                                        ))}
                                    </div>
                                    {!filtered.length && <p>没有符合条件的模型。</p>}
                                    {filtered.length > pageSize && <Pagination current={current} pageSize={pageSize} total={filtered.length} showSizeChanger={false} onChange={setPage} />}
                                </>
                            )}
                        </>
                    )}
                    {tab === "skills" && <Skills scope={scope} onUse={(skill) => open({ ...agent, skill })} />}
                    {tab === "agent" && (
                        <div className="studio-stack">
                            <h2>LibTV 文字 Agent</h2>
                            <p className="studio-copy">粘贴简报让 Agent 选择技能，或从「我的提交」继续上一轮。自动生成媒体已关闭。</p>
                            <div>
                                <Button onClick={() => open(agent)}>输入文字需求</Button>
                            </div>
                        </div>
                    )}
                    {tab === "runs" && <Runs scope={scope} onContinue={(parent) => open({ ...agent, parent })} />}
                </section>
            </div>
            {model && <ModelDetails model={model} scope={scope} onClose={() => setModel(null)} onCompose={() => open(model)} />}
            {target && (
                <RunComposer
                    target={target}
                    scope={scope}
                    onClose={() => setTarget(null)}
                    onSubmitted={(r) => {
                        cache.setQueryData<CloudRun[]>(["studio", scope, "runs"], (old) => [r, ...(old || []).filter((item) => item.id !== r.id)]);
                        void cache.invalidateQueries({ queryKey: ["studio", scope, "runs"] });
                        void cache.invalidateQueries({ queryKey: ["studio", scope, "accounts"] });
                        setTarget(null);
                        setTab("runs");
                    }}
                />
            )}
        </WorkspacePage>
    );
}
