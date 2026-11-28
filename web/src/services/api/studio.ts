import { compactApiParams, http } from "./request";

export type Provider = "libtv" | "relay";
export type StudioModel = { source: Provider; id: string; name: string; kind: string; description: string; ready: boolean };
type Snapshot<T> = { value: T | null; at: number | null; stale: boolean };
export type Accounts = {
    libtv: Snapshot<{ balance: number; suffix: string; observedAt: string }>;
    relay: Snapshot<{ balance: number | string; unit: string }>;
    libModels: Snapshot<Omit<StudioModel, "source">[]>;
    relayModels: Snapshot<Omit<StudioModel, "source">[]>;
};
export type StudioSkill = { name?: string; title?: string; description?: string; selection?: Record<string, string> };
export type CloudRun = { id: string; source: Provider; model: string; kind: string; state: string; reply: string; created: number; outputs: string[] };
export type Recipe = { id: string; name: string; category: string; description: string; steps: string[]; isFavorite: boolean; isCustom: boolean };
type Evidence = { source: string; turn: number | null };
export type DirectionPlan = { mode: string; turnCount: number; requirements: (Evidence & { label: string; value: string; previous?: string })[]; skills: (Evidence & { id: string; name: string })[] };
export type SessionSummary = { id: string; title: string; updated: string; recipe: string; status: string; jobId: string };
export type TextPacket = { sections?: { title?: string; body?: unknown; content?: unknown; text?: unknown; markdown?: unknown }[]; shots?: Record<string, unknown>[]; facts?: unknown[]; model?: string };
export type DirectorSession = SessionSummary & { engine: string; brief: string; conversationBusy: boolean; plan: DirectionPlan; messages: { role: string; text: string; created: string }[]; production?: TextPacket | null };
export type TextJob = { id: string; status: string; progress: number; detail: string; error?: string };
type RunInput = { requestId: string; source: Provider; kind: string; model: string; parent?: string; skill?: Record<string, string>; prompt: string; params: Record<string, unknown> };
const root = "/studio";
const sessionPath = (id: string) => root + "/director/" + encodeURIComponent(id);
const providerPath = root + "/providers";
const dialogueTimeout = 300_000;

export const studio = {
    resume: (signal?: AbortSignal) => http.post<{ authenticated: boolean }>("/auth/studio-resume", {}, { session: "public", timeout: 30_000, signal }),
    join: (invite: string) => http.post<{ ok: boolean }>("/auth/studio-invite", { invite }, { session: "public", timeout: 60_000 }),
    sessions: (signal?: AbortSignal) => http.get<SessionSummary[]>(root + "/director", { signal }),
    session: (id: string, signal?: AbortSignal) => http.get<DirectorSession>(sessionPath(id), { signal }),
    create: (brief: string, engine: string, recipe: string) => http.post<DirectorSession>(root + "/director", { brief, engine, recipe }),
    reply: (id: string, instruction: string, engine: string, recipe: string) => http.post<DirectorSession>(sessionPath(id) + "/chat", { instruction, engine, recipe }, { timeout: dialogueTimeout }),
    changeRecipe: (id: string, recipe: string) => http.post<DirectorSession>(sessionPath(id) + "/recipe", { recipe }),
    recipes: (signal?: AbortSignal) => http.get<Recipe[]>(root + "/recipes", { signal }),
    favorite: (id: string, value: boolean) => http.post<Recipe>(root + "/recipes/" + encodeURIComponent(id) + "/favorite", { value }),
    createRecipe: (recipe: { name: string; category: string; description: string; steps: string[]; triggers: string }) => http.post<Recipe>(root + "/recipes", recipe),
    produce: (id: string, engine: string, recipe: string, instruction: string) => http.post<TextJob>(sessionPath(id) + "/produce", { engine, recipe, instruction }),
    job: (id: string, signal?: AbortSignal) => http.get<TextJob>(root + "/jobs/" + encodeURIComponent(id), { signal }),
    canvas: (id: string) => http.post<{ url: string }>(sessionPath(id) + "/canvas", {}),
    download: async (id: string) => (await http.raw<Blob>({ method: "get", url: sessionPath(id) + "/download", responseType: "blob" })).data,
    accounts: (signal?: AbortSignal) => http.get<Accounts>(providerPath, { signal, timeout: 90_000 }),
    detail: (source: Provider, id: string, signal?: AbortSignal) => http.get<Record<string, unknown>>(providerPath + "/model", { params: { source, id }, signal, timeout: 75_000 }),
    controls: (source: Provider, id: string, signal?: AbortSignal) => http.get<Record<string, { label: string; choices: (string | number | boolean)[] }>>(providerPath + "/controls", { params: { source, id }, signal, timeout: 75_000 }),
    skills: (source: Provider, q: string, signal?: AbortSignal) => http.get<{ skills?: StudioSkill[]; candidates?: StudioSkill[]; stale?: boolean }>(providerPath + "/skills", { params: compactApiParams({ source, q }), signal, timeout: 75_000 }),
    runs: (signal?: AbortSignal) => http.get<CloudRun[]>(providerPath + "/runs", { signal }),
    refreshRun: (id: string) => http.get<CloudRun>(providerPath + "/runs/" + encodeURIComponent(id), { timeout: 90_000 }),
    submit: (input: RunInput) => http.post<CloudRun>(providerPath + "/runs", { ...input, confirm: true }, { timeout: 120_000 }),
};

export function modelsFrom(data?: Accounts): StudioModel[] {
    if (!data) return [];
    return [...(data.libModels.value ?? []).map((m) => ({ ...m, source: "libtv" as const })), ...(data.relayModels.value ?? []).map((m) => ({ ...m, source: "relay" as const }))];
}
