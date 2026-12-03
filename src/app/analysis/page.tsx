"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import type { LucideIcon } from "lucide-react";
import {
  Archive,
  ArrowLeft,
  CircleDot,
  Code2,
  Download,
  FileCode2,
  FileText,
  FolderClosed,
  GitBranch,
  RefreshCw,
  Settings,
  User,
  Workflow,
} from "lucide-react";

import {
  type Analysis,
  type BpmnChange,
  getAnalysis,
  getLatestAnalysisId,
  reportUrl,
  rerunAnalysis,
} from "@/lib/api";

const CHANGE_ICONS: Record<string, LucideIcon> = {
  userTask: User,
  manualTask: User,
  serviceTask: Settings,
  scriptTask: Settings,
  businessRuleTask: Settings,
  sendTask: Workflow,
  receiveTask: Workflow,
};

function changeIcon(change: BpmnChange): LucideIcon {
  if (CHANGE_ICONS[change.element_type]) return CHANGE_ICONS[change.element_type];
  if (change.category === "gateway" || change.category === "flow") return GitBranch;
  if (change.category === "event") return CircleDot;
  return FileText;
}

const STATUS_STYLES: Record<string, string> = {
  Added: "bg-[#F2DDCC] text-[#80583E]",
  Modified: "bg-[#FFDCC9] text-[#994A18]",
  Deleted: "bg-[#F5D5D0] text-[#8A2C1F]",
};

function inspectorHref(runId: string, fileId: string) {
  return `/code-inspector?run=${encodeURIComponent(runId)}&file=${encodeURIComponent(fileId)}`;
}

export default function AnalysisPage() {
  const router = useRouter();
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "empty" | "error">("loading");
  const [error, setError] = useState("");
  const [isRefreshing, setIsRefreshing] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const params = new URLSearchParams(window.location.search);
        const runId = params.get("run") ?? (await getLatestAnalysisId());
        if (!runId) {
          if (!cancelled) setStatus("empty");
          return;
        }
        const result = await getAnalysis(runId);
        if (!cancelled) {
          setAnalysis(result);
          setStatus("ready");
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Could not load the analysis.");
          setStatus("error");
        }
      }
    };
    load();
    return () => {
      cancelled = true;
    };
  }, []);

  const handleExport = () => {
    if (analysis) window.location.href = reportUrl(analysis.id);
  };

  const handleRerun = async () => {
    if (!analysis) return;
    setIsRefreshing(true);
    try {
      const result = await rerunAnalysis(analysis.id);
      setAnalysis(result);
      router.replace(`/analysis?run=${encodeURIComponent(result.id)}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Re-run failed.");
    } finally {
      setIsRefreshing(false);
    }
  };

  if (status !== "ready" || !analysis) {
    return <PageState status={status} error={error} />;
  }

  const changes = analysis.bpmn_changes.filter((c) => !c.structural_only);
  const files = analysis.affected_files;

  return (
    <main className="min-h-screen bg-[#FFF1E6] px-5 py-8 md:px-10">
      <div className="mx-auto max-w-[1400px]">
        {/* Page Header */}
        <div className="mb-8 flex flex-col justify-between gap-5 md:flex-row md:items-center">
          <div>
            <p className="mb-2 font-mono text-sm font-bold tracking-[0.15em] text-[#F28C45]">
              PIPELINE ID: {analysis.id}
            </p>

            <h1 className="font-mono text-3xl font-bold text-black md:text-[42px]">
              Impact Analysis Results
            </h1>
          </div>

          <div className="flex flex-wrap gap-3">
            <button
              onClick={handleExport}
              className="flex items-center gap-2 rounded-lg bg-[#EEDDD0] px-5 py-3 font-mono text-sm text-[#896953] transition hover:bg-[#E5CDBB]"
            >
              <Download size={18} />
              Export Report
            </button>

            <button
              onClick={handleRerun}
              disabled={isRefreshing}
              className="flex items-center gap-2 rounded-lg bg-[#F28C45] px-5 py-3 font-mono text-sm text-white transition hover:bg-[#E77C32] disabled:opacity-70"
            >
              <RefreshCw
                size={18}
                className={isRefreshing ? "animate-spin" : ""}
              />
              {isRefreshing ? "Re-running..." : "Re-run Analysis"}
            </button>
          </div>
        </div>

        {error && (
          <p className="mb-6 rounded-lg bg-[#F5D5D0] px-4 py-3 font-mono text-sm text-[#8A2C1F]">
            {error}
          </p>
        )}

        {/* Summary */}
        <section className="mb-10 grid grid-cols-1 gap-3 rounded-[22px] bg-white p-5 md:grid-cols-2 md:p-6 lg:grid-cols-4">
          <SummaryItem
            icon={<Archive size={19} />}
            label="TARGET REPOSITORY"
            value={analysis.repository.name}
          />

          <SummaryItem
            icon={<GitBranch size={19} />}
            label="BPMN DIFFS"
            value={`${analysis.summary.total_changes} changes`}
            suffix="detected"
          />

          <SummaryItem
            icon={<FolderClosed size={19} />}
            label="CANDIDATE SCOPE"
            value={`${analysis.summary.affected_files} files`}
            suffix="identified"
          />

          <div className="flex items-center justify-start lg:justify-end">
            <span
              className="flex items-center gap-2 rounded-md bg-[#FCE5D3] px-3 py-1.5 font-mono text-sm text-[#896953]"
              title={`Embedding: ${analysis.repository.embedder}`}
            >
              <CircleDot size={12} className="fill-[#F28C45] text-[#F28C45]" />
              {analysis.method}
            </span>
          </div>
        </section>

        {/* BPMN Changes */}
        <section className="mb-10">
          <div className="mb-5 flex items-center gap-3">
            <h2 className="font-mono text-2xl font-semibold text-black">
              BPMN Changes
            </h2>

            <span className="rounded-full bg-[#EEDDD0] px-2.5 py-1 text-xs font-semibold text-black">
              {changes.length}
            </span>
          </div>

          {changes.length === 0 ? (
            <p className="rounded-xl bg-white p-4 font-mono text-sm text-[#896953]">
              The two BPMN versions have no semantic differences.
            </p>
          ) : (
            <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
              {changes.map((change) => {
                const Icon = changeIcon(change);

                return (
                  <div
                    key={change.id}
                    className="rounded-xl bg-white p-4 transition hover:shadow-sm"
                  >
                    <div className="mb-3 flex items-center justify-between">
                      <span className="flex items-center gap-1 rounded bg-[#F0EBE8] px-2 py-1 font-serif text-[11px] text-[#896953]">
                        <Icon size={12} />
                        {change.type}
                      </span>

                      <span
                        className={`rounded-full px-2.5 py-1 text-[11px] font-semibold ${
                          STATUS_STYLES[change.status] ?? STATUS_STYLES.Modified
                        }`}
                      >
                        {change.status}
                      </span>
                    </div>

                    <h3 className="font-semibold text-[#222222]">
                      {change.title}
                    </h3>

                    {change.previous_title && (
                      <p className="mt-1 font-serif text-xs text-[#896953]">
                        Previously: {change.previous_title}
                      </p>
                    )}

                    <p className="mt-1 font-serif text-xs text-[#896953]">
                      ID: {change.element_id}
                      {" • "}
                      {change.affected_file_count} file
                      {change.affected_file_count === 1 ? "" : "s"}
                    </p>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* Affected Source Code */}
        <section>
          <div className="mb-5">
            <h2 className="font-mono text-2xl font-semibold text-black">
              Potentially Affected Source Code
            </h2>

            <p className="mt-1 font-mono text-sm text-[#896953]">
              Ranked by semantic similarity between the BPMN changes and the indexed code
            </p>
          </div>

          {files.length === 0 ? (
            <p className="rounded-xl bg-white p-4 font-mono text-sm text-[#896953]">
              No source code reached the relevance threshold for these changes.
            </p>
          ) : (
            <>
              {/* Desktop Table */}
              <div className="hidden overflow-hidden rounded-xl bg-white md:block">
                <table className="w-full border-collapse text-left">
                  <thead className="bg-[#EEE9E5] text-xs font-semibold text-black">
                    <tr>
                      <th className="px-7 py-4">File Name</th>
                      <th className="px-5 py-4">File Path</th>
                      <th className="px-5 py-4">Relevance Score</th>
                      <th className="px-7 py-4 text-center">Action</th>
                    </tr>
                  </thead>

                  <tbody>
                    {files.map((file) => (
                      <tr
                        key={file.id}
                        className="border-b border-[#EEE9E5] last:border-0 hover:bg-[#FFFCF9]"
                        title={file.explanation}
                      >
                        <td className="px-7 py-4">
                          <div className="flex items-center gap-2">
                            <div className="rounded-md bg-[#FFF1E6] p-2 text-[#F28C45]">
                              <FileText size={19} />
                            </div>

                            <div>
                              <p className="font-medium text-black">
                                {file.name}
                              </p>
                              <p className="font-serif text-xs text-[#896953]">
                                {file.description} • {file.lines} lines
                              </p>
                            </div>
                          </div>
                        </td>

                        <td className="px-5 py-4">
                          <span className="rounded bg-[#F0EBE8] px-2 py-1 font-serif text-xs text-[#896953]">
                            {file.path}
                          </span>
                        </td>

                        <td className="px-5 py-4">
                          <div className="flex items-center gap-3">
                            <span className="rounded-lg bg-[#FFF1E6] px-3 py-2 font-mono text-sm text-[#F28C45]">
                              {file.score}%
                            </span>

                            <div className="h-1.5 w-24 overflow-hidden rounded-full bg-[#EDE5DF]">
                              <div
                                className="h-full rounded-full bg-[#F28C45]"
                                style={{ width: `${file.score}%` }}
                              />
                            </div>
                          </div>
                        </td>

                        <td className="px-7 py-4 text-center">
                          <Link
                            href={inspectorHref(analysis.id, file.id)}
                            className="inline-flex items-center gap-1.5 rounded-md bg-[#F28C45] px-3 py-2 text-sm text-white transition hover:bg-[#E77C32]"
                          >
                            <Code2 size={15} />
                            View Code
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Mobile Cards */}
              <div className="grid gap-3 md:hidden">
                {files.map((file) => (
                  <div
                    key={file.id}
                    className="rounded-xl bg-white p-4"
                  >
                    <div className="flex items-center gap-3">
                      <div className="rounded-md bg-[#FFF1E6] p-2 text-[#F28C45]">
                        <FileCode2 size={20} />
                      </div>

                      <div className="min-w-0">
                        <p className="font-medium text-black">{file.name}</p>
                        <p className="break-all font-serif text-xs text-[#896953]">
                          {file.path}
                        </p>
                      </div>
                    </div>

                    <div className="mt-4 flex items-center justify-between">
                      <span className="font-mono text-sm text-[#F28C45]">
                        Relevance: {file.score}%
                      </span>

                      <Link
                        href={inspectorHref(analysis.id, file.id)}
                        className="rounded-md bg-[#F28C45] px-3 py-2 text-sm text-white"
                      >
                        View Code
                      </Link>
                    </div>

                    <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[#EDE5DF]">
                      <div
                        className="h-full rounded-full bg-[#F28C45]"
                        style={{ width: `${file.score}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}
        </section>

        {/* Back Button */}
        <Link
          href="/upload"
          className="mt-10 inline-flex items-center gap-3 font-mono text-base text-black transition hover:text-[#F28C45]"
        >
          <ArrowLeft size={20} />
          Back to Upload
        </Link>
      </div>
    </main>
  );
}

function PageState({
  status,
  error,
}: {
  status: "loading" | "ready" | "empty" | "error";
  error: string;
}) {
  return (
    <main className="min-h-screen bg-[#FFF1E6] px-5 py-8 md:px-10">
      <div className="mx-auto flex max-w-[1400px] flex-col items-center gap-4 py-24 text-center">
        {status === "loading" && (
          <>
            <RefreshCw size={28} className="animate-spin text-[#F28C45]" />
            <p className="font-mono text-sm text-[#896953]">Loading analysis results...</p>
          </>
        )}

        {status === "empty" && (
          <>
            <h1 className="font-mono text-2xl font-bold text-black">No analysis yet</h1>
            <p className="font-mono text-sm text-[#896953]">
              Upload two BPMN versions to start an impact analysis.
            </p>
          </>
        )}

        {status === "error" && (
          <>
            <h1 className="font-mono text-2xl font-bold text-black">Could not load results</h1>
            <p className="max-w-[640px] font-mono text-sm text-[#8A2C1F]">{error}</p>
          </>
        )}

        {status !== "loading" && (
          <Link
            href="/upload"
            className="mt-2 inline-flex items-center gap-2 rounded-lg bg-[#F28C45] px-5 py-3 font-mono text-sm text-white transition hover:bg-[#E77C32]"
          >
            <ArrowLeft size={18} />
            Go to Upload
          </Link>
        )}
      </div>
    </main>
  );
}

function SummaryItem({
  icon,
  label,
  value,
  suffix,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
  suffix?: string;
}) {
  return (
    <div className="flex min-w-0 items-center gap-3">
      <div className="shrink-0 rounded-lg bg-[#FFF1E6] p-3 text-[#F28C45]">
        {icon}
      </div>

      <div className="min-w-0">
        <p className="font-mono text-[11px] text-[#333333]">{label}</p>

        <p className="truncate text-lg font-semibold text-black">
          {value}
          {suffix && (
            <span className="ml-1 text-sm font-normal">{suffix}</span>
          )}
        </p>
      </div>
    </div>
  );
}
