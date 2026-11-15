# ChitraguptAI

**Find the provision that applied in a given academic year and trace it to the original source.**

ChitraguptAI is a policy research system for Indian higher education. It brings together a reviewed document catalog, passage search, and clause-level amendment history. Analysts can compare wording across academic years and inspect which institutional policies depend on a changed provision.

[Live demo](https://chitraguptai.vercel.app/) · [Public document catalog](https://chitraguptai.vercel.app/documents)

![ChitraguptAI landing page with its policy research tools and Regulation 3 example](docs/images/chitraguptai-home.png)

The hosted viewer stays online independently of the pilot backend. Search, source previews, answers, comparison, lineage, and the workspace require the backend to be reachable.

## Explore the pilot

The reviewed corpus covers the 2020 University Grants Commission (UGC) Open and Distance Learning and Online Programmes Regulations and their 2021, 2022, and 2024 amendments. The pilot uses this series to show how an amendment can replace a specific proviso within a larger regulation.

| Feature | What you can inspect |
| --- | --- |
| [Document catalog and search](https://chitraguptai.vercel.app/documents?q=academic%20audit) | Browse four reviewed editions and search for passages in the original 2020 regulation. Open a result at its source page. |
| [Source-backed questions](https://chitraguptai.vercel.app/ask?q=How%20often%20is%20a%20third-party%20academic%20audit%20required%3F) | Ask how often a third-party academic audit is required. The reviewed result quotes the five-year requirement and opens PDF page 79. |
| [Applicable wording and lineage](https://chitraguptai.vercel.app/lineage?provision=ugc-odl-online-3-a-i-proviso-1&academic_year=2024) | Select a provision and an academic year. Inspect its applicable wording, revision history, and linked source. The impact view lists the three provisos changed by the 2024 amendment. |
| [Side-by-side comparison](https://chitraguptai.vercel.app/compare?run=1&leftProvision=ugc-odl-online-3-a-i-proviso-1&leftYear=2021&rightProvision=ugc-odl-online-3-a-i-proviso-1&rightYear=2024) | Compare the first proviso of Regulation 3(A)(i) in 2021–22 and 2024–25. The result labels the relationship as reviewed amendment succession and cites both versions. |
| [Evidence investigation](https://chitraguptai.vercel.app/investigate?q=How%20did%20Regulation%203%28A%29%28i%29%2C%20first%20proviso%20change%20in%202024%3F) | Ask what changed in 2024. The workflow checks the applicable wording, follows its predecessor, and shows the evidence and tool outcomes. |
| [Source and extraction viewer](https://chitraguptai.vercel.app/intake) | Inspect the source version and page alongside extraction status and reviewed metadata. |
| [Policy review workspace](https://chitraguptai.vercel.app/workspace) | With authorized access, inspect institutional policies, discuss them, and resolve assigned review cases with a recorded disposition. The pilot uses labeled synthetic institutional policies. |

### A partial amendment, from both sides

The 2021 wording described a three-year validity period and a follow-up review. The 2024 wording continues the requirements from the July–August 2024 academic session until further notification. Selecting the academic year tells the service which reviewed revision to return.

![Live comparison of the 2021–22 and 2024–25 Regulation 3 proviso with both source passages](docs/images/chitraguptai-compare.png)

### A question with its source page

The reviewed audit question returns the original wording beside the rendered PDF page. A reader can check the requirement in context.

![Verified academic audit result alongside PDF page 79](docs/images/chitraguptai-ask.png)

### An investigation with its evidence trail

The change investigation shows the current and prior wording, the sources it used, and the steps that verified the amendment.

![Investigation of the 2024 amendment with citations and the lookup steps](docs/images/chitraguptai-investigate.png)

## Architecture

```mermaid
flowchart LR
    Sources["Official PDFs and source snapshots"] --> Intake["Checksum, extraction and review"]
    Intake --> Files["Versioned source and extraction files"]
    Intake --> Catalog["PostgreSQL catalog and verified revisions"]
    Catalog --> Search["OpenSearch passage index"]
    Catalog --> Graph["Neo4j lineage projection"]
    Viewer["Next.js viewer"] --> API["FastAPI policy and evidence services"]
    MCP["Read-only MCP tools"] --> API
    API --> Catalog
    API --> Files
    API --> Search
    API --> Graph
    API -.-> Selector["Optional local Qwen3 excerpt selector"]
    Catalog --> Outbox["Transactional publication outbox"]
    Outbox --> Kafka["Outbox relay and Kafka"]
    Kafka --> Worker["Dependent-policy review worker"]
    Worker --> Catalog
```

### Source identity survives re-indexing

A source URL can serve different bytes over time. The importer stores a versioned snapshot and records its SHA-256 checksum. The catalog can distinguish two snapshots from the same URL, and a citation can return to the version it originally used.

pypdfium2 extracts native text page by page. A separate Docling path preserves layout and can use OCR when a scan lacks usable text. Extraction runs record the method and version. Passage validation checks the artifact checksum, physical PDF page, offsets, and saved text. Search chunks can change while these source coordinates remain stable.

[Source importer](corpus/import_source.py) · [Native extraction](corpus/extract.py) · [Layout and OCR](corpus/layout.py) · [Evidence validation](corpus/evidence.py)

### Applicability belongs to a provision revision

An edition identifies a published document. A provision has a stable identity across editions, and a revision records wording for a specific applicability period. This structure preserves unaffected clauses when an amendment changes only a few provisos. Publication date and the academic year when wording applies have different roles in the catalog.

PostgreSQL stores reviewed revisions and their source evidence. Neo4j projects the verified relationships so the service can inspect predecessors and dependencies. The comparison service resolves both requested periods before it classifies their relationship. A missing source or an unverified path produces an evidence gap or a partial result.

[Lineage schema](corpus/lineage.sql) · [Reviewed revisions](corpus/lineage_catalog.py) · [Graph projection](corpus/lineage_graph.py) · [Comparison](corpus/compare_provisions.py)

### Retrieval earns its place through measurement

Identifier lookup handles exact notification numbers. OpenSearch BM25 ranks passages by the query terms they contain and how distinctive those terms are in the corpus. It is the public pilot default and serves evidence without an embedding model.

Embeddings represent text as vectors so a search can also find passages that use different terms. The multilingual experiments evaluate E5 Small and Base using ONNX. Reciprocal rank fusion combines the lexical and dense result lists using their ranks. A separate local runtime supports pinned Qwen3 embedding and reranking models. The reranker scores a short list one query–passage pair at a time.

[Search](corpus/search.py) · [Ranking](corpus/ranked_search.py) · [ONNX models](corpus/onnx_search.py) · [Multilingual evaluation](corpus/evaluate_multilingual.py)

### Models select evidence within a controlled request

Ask first checks scope. A reviewed question can return a supported result after the service verifies its source text. Other questions retrieve a small packet of checked passages. The optional local Qwen3 0.6B Q8 model runs through llama.cpp and returns structured JSON with up to three excerpt IDs or an evidence gap.

The service checks the schema and confirms that every selected ID belongs to the request. Selected excerpts appear as candidates for review. When the model is unavailable, the service can still return evidence from retrieval. It reports invalid output or insufficient evidence as explicit states. This keeps response generation out of the critical path for reviewed answers and preserves usable source material during a model outage.

Investigate uses a small LangGraph workflow for change questions. It reads the applicable revision and follows a predecessor only when the requested year introduced that revision and the evidence names a predecessor. If the second lookup fails verification, the workflow preserves the current citation and marks the result partial. Tool calls use typed inputs, a six-call budget, and a 20-second deadline.

[Answer path](corpus/answer.py) · [Pinned model runtime](corpus/model_runtime.py) · [Investigation workflow](corpus/investigation.py) · [Tool budgets](corpus/investigation_run.py)

### Publication and review tolerate event replay

Publishing an edition writes the publication state and an outbox record in a single PostgreSQL transaction. A relay sends the event to Kafka. If it crashes after Kafka accepts the event, the worker can receive that event again. The consumer commits its Kafka offset after processing, and the database deduplicates case creation. The worker checks the active publication before opening an affected-policy case.

The browser and read-only Model Context Protocol (MCP) tools share the public FastAPI evidence routes. The private workspace checks the caller's grants before returning policies or cases. OpenSearch and Neo4j are rebuildable from the reviewed data and source artifacts. The pilot validation workflow exercises API and MCP parity, interrupted publication, replay, and restore.

[Publication transaction](corpus/publication.py) · [Kafka relay](corpus/publication_relay.py) · [Review worker](corpus/publication_worker.py) · [MCP tools](corpus/mcp_server.py) · [Pilot validation](.github/workflows/pilot-validation.yml)

## Measured retrieval results

The expanded benchmark contains **53 official UGC PDFs, 1,111 pages, and 106 held-out questions**. It checks whether each of the 110 labeled passages appears in the first five results. A question counts as complete when the results contain all of its required passages.

| Profile on the expanded index | Required passages in top five | Questions with all required evidence |
| --- | ---: | ---: |
| BM25 | 71 / 110 | 69 / 106 |
| BM25 + multilingual E5 Small | 78 / 110 | 75 / 106 |

The E5 Small gain comes from offline evaluation. In a separate local serving test, warm p95 retrieval latency was **465 ms for BM25** and **2.28 s for the E5 Base hybrid path**. Each profile handled 111 requests at concurrency ten. The measurement includes retrieval and evidence validation and excludes API transport and catalog reads. The pilot kept BM25 within its one-second retrieval budget.

E5 Small serving latency remains unmeasured. All five original Hindi diagnostic queries missed at five in the benchmark. The expanded corpus is an evaluation dataset. The public pilot serves the narrower reviewed corpus.

[Expanded corpus benchmark](https://github.com/bvnaik05/ChitraguptAI/commit/8fb2ea558ea1c856bf68c6ec5707f76a1c852c93) · [Multilingual benchmark](https://github.com/bvnaik05/ChitraguptAI/commit/d83cb47779a236a9ccd1108bf33f5d4af3865827) · [Serving benchmark](https://github.com/bvnaik05/ChitraguptAI/commit/dd8b74cd25e8df78444b6e8a64e229ba342f4643)
