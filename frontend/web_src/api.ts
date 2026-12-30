// Typed interface to the existing local Python service; no networking changes.
type SettingValue = string | number | boolean | null;
type MatchSettings = Record<string, SettingValue>;
type DesktopSettings = {
  experimental_file: string;
  output_figure: string;
  output_matchlist: string;
  x_axis_mode: "2theta" | "d";
  y_axis_mode: "sqrt" | "intensity";
  target_search: string;
  downloads_search_days: number;
};
interface RuntimeConfig {
  match: MatchSettings;
  desktop: DesktopSettings;
  warnings: string[];
  native_file_picker: boolean;
}
type ReferenceKey = "cache_file" | "composition_file";
type FileKind = "cache" | "composition" | "experimental";
interface ReferenceFound { path: string | null; message: string }
type DiscoveryResult = Partial<Record<ReferenceKey, ReferenceFound>>;
interface MatchingRun {
  id: number;
  shift: number;
  structures: number;
  total_structures: number;
  seconds: number;
  top: number;
  guess: number;
  target: number;
}
type RunState = "idle" | "running" | "stopping" | "stopped" | "done" | "error";
interface MatchingStage {
  name: string;
  completed: number;
  total: number | null;
  unit: string;
  detail: string;
  elapsed_seconds: number;
}
interface MatchingStatus {
  state: RunState;
  error: string;
  progress: [number, number, number, number];
  stage?: MatchingStage | null;
  generation: number;
  logs: string[];
  runs: MatchingRun[];
}
interface ResultRow {
  rank?: number;
  display_id: string;
  full_name: string;
  composition?: string;
  score?: number | null;
  percentile?: number;
  structure_index: number;
}
interface ResultPage { total: number; rows: ResultRow[] }
interface TraceSeries { x: number[]; y: number[] }
interface DiffractionTrace {
  simulated: TraceSeries;
  experimental: TraceSeries;
  x_label: string;
  y_label: string;
}
interface CompositionHit {
  run: number;
  display_id: string;
  structure_index: number;
  rank: number | null;
  score: number | null;
}
interface CompositionSearch {
  formula: string;
  total: number;
  unique: number;
  runs: number;
  hits: CompositionHit[];
}
interface StartPayload {
  match: MatchSettings;
  desktop: Pick<DesktopSettings, "experimental_file" | "output_figure" | "output_matchlist"> & {
    x_axis_mode: string;
    y_axis_mode: string;
  };
}
interface ExportPayload {
  run: number;
  kind: "figure" | "csv";
  path: string;
  x_mode: string;
  y_mode: string;
  index?: number;
}

const sessionToken = document.querySelector<HTMLMetaElement>('meta[name="pxrd-token"]')?.content;
async function api<T>(path: string, body?: object): Promise<T> {
  const headers: Record<string, string> = {"X-PXRD-Token": sessionToken ?? ""};
  const options: RequestInit = {headers};
  if (body !== undefined) {
    options.method = "POST";
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch("/api/" + path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Request failed");
  return result as T;
}

// Headless-service fallback: a browser picker cannot expose absolute paths.
// Send only the selected experimental file, never reference data.
async function importExperimental(file: File): Promise<{path: string}> {
  const response = await fetch("/api/" + query("experimental", {filename: file.name}), {
    method: "POST",
    headers: {"X-PXRD-Token": sessionToken ?? "", "Content-Type": "application/octet-stream"},
    body: file
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Could not import experimental pattern");
  return result as {path: string};
}

function query(path: string, params: Record<string, string | number>): string {
  return path + "?" + new URLSearchParams(
    Object.entries(params).map(([key, value]) => [key, String(value)])
  );
}
function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
