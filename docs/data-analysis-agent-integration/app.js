import { renderDataAnalysisAgent } from "./showcase.js";

const root = document.getElementById("showcase-content");
const fixtureUrl = new URL("./data/demo-data.json", import.meta.url);

async function start() {
  try {
    const response = await fetch(fixtureUrl, { cache: "no-cache" });
    if (!response.ok) throw new Error(`Showcase fixture request failed (${response.status}).`);
    const bundle = await response.json();
    if (bundle.bundle_schema_version !== "1.1" || !Array.isArray(bundle.demo_examples)) {
      throw new Error("This showcase requires its local v1.1 example fixture.");
    }
    renderDataAnalysisAgent(root, bundle, { context: "agent-evaluator-kit" });
  } catch (error) {
    root.replaceChildren();
    const heading = document.createElement("h1");
    const message = document.createElement("p");
    heading.textContent = "Showcase data are unavailable";
    message.textContent = `${error?.message ?? error} Serve this folder over HTTP to preview it.`;
    root.append(heading, message);
  }
}

start();
