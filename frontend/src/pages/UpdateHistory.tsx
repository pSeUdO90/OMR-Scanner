import { Link } from "react-router-dom";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import PageTitle from "../components/PageTitle";
import { useAppVersion } from "../components/BrandAttribution";
import revisionHistory from "../../../CHANGELOG.md?raw";
import "./updateHistory.css";

const sourceRepo = "https://github.com/pseudo90/omr-scanner";
const releaseNotes = Object.entries(import.meta.glob<string>("../../../docs/Release-*.md", {
  eager: true, import: "default", query: "?raw",
})).flatMap(([path, text]) => {
  const version = path.match(/Release-(\d+(?:\.\d+)+)\.md$/)?.[1];
  return version ? [{ version, path: `docs/Release-${version}.md`, text: text.replace(/^# [^\r\n]+\r?\n/, "") }] : [];
}).sort((a, b) => b.version.localeCompare(a.version, undefined, { numeric: true }));

function Notes({ text, path, detail = false }: { text: string; path: string; detail?: boolean }) {
  const base = `${sourceRepo}/blob/cursor/import-omr-json-79f5/${path}`;
  return <Markdown remarkPlugins={[remarkGfm]} components={{
    h2: ({ children }) => detail ? <h4>{children}</h4> : <h3>{children}</h3>,
    a: ({ href, children }) => {
      const local = releaseNotes.find(({ path }) => href === path);
      return local ? <a href={`#release-${local.version}`}>{children}</a> :
        <a href={href && new URL(href, base).href}>{children}</a>;
    },
  }}>{text}</Markdown>;
}

export default function UpdateHistory() {
  const installed = useAppVersion();
  return <div className="update-history">
    <PageTitle icon="settings" subtitle="See what changed in each version of OMR."
      actions={<Link className="btn secondary" to="/settings">Back to Settings</Link>}>Update History</PageTitle>
    {installed && <p className="update-history-installed">Running version <strong>v{installed}</strong></p>}
    {releaseNotes.map(({ version, path, text }) => <article className="card update-history-release" key={version} id={`release-${version}`}>
      <h3>v{version}{version === installed && <span className="update-history-badge">Current version</span>}</h3>
      <Notes text={text} path={path} detail />
    </article>)}
    <section className="card update-history-release" aria-label="All versions">
      <Notes text={revisionHistory.replace(/^# [^\r\n]+\r?\n/, "## All versions\n")} path="CHANGELOG.md" />
    </section>
  </div>;
}
