# Local Inference, Layer by Layer

**Strata vs. Magnitude — with oMLX, llama-cpp-rs, and vLLM as technical reference points**

An evidence-led comparison of architecture, product fit, trade-offs, motivations, and intended users. The primary head-to-head is **Strata vs. Magnitude** because they are the two desktop application + inference-engine products in the requested set. The other three codebases are not forced into that same product category.

> **Research boundary.** This is a static review of public source files, manifests, project documentation, and first-person launch material available on the repositories' main branches during research. No model was downloaded, no inference engine was executed, and no independent benchmark or security audit was performed. Project-published performance figures are labeled accordingly.

## 01 — Executive verdict

**There is no defensible universal winner.** The better choice depends on the workload, the exact model family, hardware generation, and whether the priority is single-machine model reach or concurrent local agents.

- **Choose Strata for evaluation first** when the goal is running one of its explicitly documented, very large sparse models on consumer hardware—especially when older NVIDIA/AMD generations, detailed memory controls, or OpenAI + Anthropic-compatible local serving matter.
- **Choose Magnitude for evaluation first** when several long-lived coding agents share one workstation and per-device kernel tuning, dynamic memory, prefix sharing, and automatic model lifecycle are central requirements.
- **Choose oMLX instead** for an Apple Silicon–only serving control plane with persistent hot/cold KV cache, multi-model management, embeddings/rerankers, and a native menu-bar app.
- **Choose vLLM instead** for scheduled, distributed, high-throughput serving across a broad model and accelerator ecosystem.
- **Choose llama-cpp-rs instead** when embedding llama.cpp directly in a Rust application is the requirement; it is a binding layer, not a competing end-user application.

**Bottom line:** Strata's sharpest differentiator is its explicit whole-machine execution strategy for supported large MoE models. Magnitude's is the combination of its Seismic compiler/runtime and agent-oriented serving policy. A same-machine, same-model benchmark is still required before claiming either is faster.

## 02 — Scope, method & confidence

The request names five codebases but later says “these two applications.” This report resolves that ambiguity by comparing **Strata and Magnitude head-to-head**, then analyzing **oMLX, llama-cpp-rs, and vLLM** as adjacent architectural alternatives.

| Evidence class | How it is used here | Confidence |
| --- | --- | --- |
| Source manifests and implementation files | Establish languages, component boundaries, feature flags, typed errors, scheduler/cache structure | **Verified by inspection**; not runtime-verified |
| Current project documentation | Establish intended behavior, compatibility floors, installation paths, and published measurements | **Verified as published claims** |
| First-person launch posts / README quotations | Establish creator motivation without inventing intent | **Verified attribution** |
| Comparative judgments | Infer fit from documented architecture and constraints | **Reasoned**, not benchmark-verified |
| Head-to-head speed, quality, energy use, security | No controlled test was run and no matching benchmark was found | **Unverifiable here** |

The repository trees and representative implementation files were inspected, including Strata's engine tests, Magnitude's Rust workspace and architecture contracts, oMLX's cache interface, llama-cpp-rs's crate API/manifest, and vLLM's V1 scheduler. This is deeper than a feature-list comparison, but it is **not** a line-by-line audit of every file in five large, fast-moving repositories.

## 03 — Five projects, three categories

| Project | Actual category | Primary optimization target | License observed |
| --- | --- | --- | --- |
| **Strata** | Desktop app + terminal + local server + native inference engines | Large supported sparse models across GPU, RAM, CPU, and SSD on consumer machines | MIT; third-party/model licenses remain separate |
| **Magnitude** | Desktop/CLI/Docker product + Rust engine + Seismic compiler/runtime | Local agents, per-device execution selection, tiered model residency | Apache-2.0 |
| **oMLX** | Apple Silicon inference server + web admin + native macOS menu-bar app | Continuous batching, persistent tiered KV cache, multi-model operations | Apache-2.0 |
| **llama-cpp-rs** | Rust wrappers and sys bindings around llama.cpp | Tracking llama.cpp closely while exposing typed Rust wrappers | Crate manifest: MIT **or** Apache-2.0 |
| **vLLM** | Inference library and production serving engine | Memory-efficient, scheduled, distributed, high-throughput serving | Apache-2.0 |

Comparing all five on “tokens per second” alone would be a category error. A Rust FFI binding, a Mac control plane, a datacenter serving engine, and two consumer desktop products solve different parts of the deployment problem.

## 04 — Head-to-head at a glance

| Dimension | **Strata** | **Magnitude** |
| --- | --- | --- |
| Core thesis | Place hot work/experts on GPU, compute or fetch misses through the rest of the machine | Compile/select implementations for the actual device, then orchestrate tiered residency for agents |
| Implementation | C++/CUDA/HIP/SYCL/Metal engines; Python terminal/server; Tauri + Node/web app | Rust engine/service; Seismic language, compiler, runtime; CPU/Metal/CUDA/Vulkan backends |
| Product surfaces | Desktop installer, `strata` terminal, local HTTP server, MCP setup, source/Docker paths | Desktop installer, headless CLI, Docker, local service/API |
| Agent posture | Coding-tool connections, parallel sessions, prompt/conversation caches | Explicitly designed around concurrent, long-running local agents |
| Model posture | Curated families and documented packs with model-specific memory guidance | GGUF checkpoints within registered/supported families, including compatible fine-tunes/quants |
| Compatibility posture | Explicit per-family/per-GPU guides, including several older GPU lines | Explicit backend floors and runtime capability detection; CPU fallback |
| Strongest niche | Model reach and hardware-specific control on a single consumer PC | Self-optimizing local execution for multiple agent sessions |
| Main caution | Model/path specificity and substantial memory/storage/tuning considerations | Custom compiler/runtime complexity and uneven qualification across the broad compatibility envelope |

## 05 — The shared technical foundation

Both lead products exploit the same economic fact: **a mixture-of-experts model does not need every expert weight in the fastest memory for every token**. Capacity and bandwidth can be traded across a hierarchy.

| Layer | Strata's documented role | Magnitude's documented role |
| --- | --- | --- |
| **GPU / VRAM** | Shared layers, routers, KV/state, hot expert cache; remaining VRAM adapts to observed expert use | Shared layers and hot experts; implementation and placement selected for the device |
| **System RAM / CPU** | Experts can remain pinned; the CPU computes cache misses in place concurrently with GPU work | Next residency tier; CPU backend also supports GPU-less machines |
| **SSD** | Model files and, for the flagship documented Qwen path, a large n-gram/PLE lookup structure; low-RAM modes can map/read experts | Cold expert tier with prediction and prefetch toward RAM/VRAM; direct uncached reads are documented |
| **Reuse** | Prefix/conversation state, model-specific KV streaming and cache options | Flexing KV allocation and shared prefix caches for concurrent agents |
| **Decode acceleration** | Model-specific MTP/drafters and prompt lookup with measured acceptance/cost policy | Model/drafter pairing plus speculative decoding in the engine |

The important distinction is not “one uses RAM and the other does not.” It is **where each project places intelligence**: Strata documents adaptive, model-specific execution paths; Magnitude makes device-specific candidate generation/selection a first-class compiler problem.

## 06 — Strata: architecture deep dive

Strata's public architecture is deliberately concrete about what lives where for its flagship sparse-model path. Its documentation describes attention/mixers and shared work on the GPU, an adaptive expert cache in spare VRAM, all experts in RAM where capacity allows, and CPU evaluation of experts absent from the card. [[S1]](https://github.com/Niko1221/Strata/blob/main/docs/HOW_IT_WORKS.md)

- **Hybrid execution, not just offload:** missed experts can be computed by CPU kernels while the GPU handles cached experts; this differs conceptually from simply waiting for every missing weight to cross PCIe.
- **Adaptive behavior with explicit policy:** engine tests exercise coverage-band defaults and backend-specific switches, showing that adaptive cache behavior is treated as testable policy rather than an undocumented heuristic. [[S2]](https://github.com/Niko1221/Strata/blob/main/engine/src/core/adapt_coverage_rules_test.cpp)
- **Long-context controls:** documented options include KV precision, streaming a resident window from RAM, and allowing KV allocation to grow as sessions need it.
- **Speculation with verification:** MTP/drafter tokens and prompt lookup are checked by the full model; published documentation distinguishes speed gains from output-quality effects.
- **Polyglot product boundary:** native engines are surrounded by Python orchestration/serving and a Tauri/Node/web desktop experience. [[S3]](https://github.com/Niko1221/Strata/blob/main/AGENTS.md)

This specificity is a strength for supported paths and a warning against assuming equivalent behavior for every model/backend combination.

## 07 — Magnitude: architecture deep dive

Magnitude separates **inference meaning and policy** from **numerical compilation and physical execution**. The engine owns model interpretation, generation, scheduling, and state; Seismic owns compilation, device resources, and execution. [[S4]](https://github.com/magnitudedev/magnitude/blob/main/inference/README.md)

- **Seismic as the USP:** authored computations become candidate physical implementations; a compiler/evaluator selects for a hardware/backend deployment. Its own architecture document correctly notes that finite measurement does not prove a general optimality bound. [[S5]](https://github.com/magnitudedev/magnitude/blob/main/inference/docs/seismic/overview.md)
- **Clear ownership boundaries:** service admission/fairness, generation state, model execution, logical state, and transport are separate contracts. [[S6]](https://github.com/magnitudedev/magnitude/blob/main/inference/docs/engine/overview.md)
- **Workspace depth:** the Rust manifest contains dedicated scheduler, batching, generation, grammar, state, cost-model, executor, family, service, compiler, runtime, topology, and backend crates.
- **Agent-oriented resource policy:** public launch material emphasizes dynamic heap growth/release, shared prefixes, automatic on-demand loading, and idle shutdown.
- **Measurement discipline:** project instructions require hardware measurements through `mrig`, alternating A/B runs for performance evidence, and correctness before timing. [[S7]](https://github.com/magnitudedev/magnitude/blob/main/inference/AGENTS.md)

The design is ambitious and unusually explicit about correctness contracts. Its breadth also makes real-device qualification—not architecture diagrams—the decisive adoption test.

## 08 — Memory, caching & concurrency

| Question | Strata | Magnitude |
| --- | --- | --- |
| What is the central scarce resource? | Fast memory for shared state and hot experts, plus CPU/PCIe/SSD bandwidth for misses | Device-specific compute efficiency plus memory shared by multiple long-lived sessions |
| How is model capacity expanded? | Expert cache + RAM-resident experts + low-RAM/mapped modes + model-specific lookup structures | GPU/RAM/SSD expert tiers + prediction/prefetch |
| How is repeated work avoided? | Prefix reuse, conversation parking/persistence on documented paths, chunked prefill | Shared prefix caches, logical history/checkpoints/forks in engine contracts |
| How does concurrency affect design? | Parallel slots and cache controls exist; documentation includes multi-agent cases | A founding requirement: concurrent agents, dynamic memory, fairness/admission, idle resource return |
| What must be measured? | Expert hit rate, CPU-vs-copy policy, draft acceptance, prompt length, backend, RAM pressure | Candidate selection, cold-tier latency, KV growth/shrink behavior, batch composition, agent working set |

**Reasoned trade-off:** Strata's detailed knobs can expose more control to advanced users but increase the number of interacting states. Magnitude's automation can reduce setup burden, but users must trust profiling, candidate selection, and lifecycle policy to make the right choice on their machine.

Neither product's cache should be confused with a model-quality guarantee. Quantization, long-context retrieval, speculative acceptance, and output parity require separate tests.

## 09 — Hardware & model support

**Strata publishes model- and backend-specific guides.** Its current documentation names NVIDIA Pascal through Blackwell-era families, AMD RDNA2/3/4 and Strix Halo, Intel Arc B-series, Apple Silicon, and DGX Spark. That breadth is valuable, but support must be checked per model family—not inferred from a GPU logo alone. [[S8]](https://github.com/Niko1221/Strata#hardware)

**Magnitude publishes backend floors and exclusions.** CUDA starts at compute capability 8.0; Vulkan covers a wider vendor/generation envelope with explicit feature requirements; Metal requires Apple Silicon with macOS 15; CPU fallback covers x86-64-v2/AArch64. Crucially, its compatibility document labels some older/64-wide/no-fp16 Vulkan paths as **pending physical conformance**. [[S9]](https://github.com/magnitudedev/magnitude/blob/main/inference/docs/compatibility.md)

| Selection question | Practical implication |
| --- | --- |
| Older GPU already owned? | Check Strata's exact guide and Magnitude's Vulkan qualification notes; do not rely on “any hardware” shorthand |
| Windows or Linux ARM? | Magnitude publishes ARM installer/backend paths; verify the exact model and device |
| Arbitrary GGUF file? | Magnitude promises supported-family GGUFs, not every GGUF architecture; Strata is curated by family/pack |
| Maximum architecture breadth? | vLLM documents 200+ architectures; oMLX inherits MLX-family breadth and adds external GGUF paths |

## 10 — Product experience, API & operations

| Area | Strata | Magnitude |
| --- | --- | --- |
| First run | Desktop app downloads an appropriate engine where needed; terminal offers `strata launch` planning/setup | Profiles the machine, recommends models, and performs device-specific tuning/compilation |
| Integration | `strata connect`; OpenAI- and Anthropic-compatible serving; MCP server for setup/management | One-click agent connections; OpenAI-compatible API documented in the README |
| Operations | Terminal monitor, hardware/model telemetry, explicit launch/access/API-key controls, update channels | Desktop/headless/Docker paths, worker supervision, on-demand model load and idle shutdown |
| Privacy claim | Detailed privacy document: no telemetry, local inference, user-initiated downloads, signed updates and pinned model hashes | README states prompts/files/models stay local and no internet is needed after model download |
| Network exposure | Loopback by default; LAN/tunnel options exist, with key generation/warnings documented | Treat bind/authentication behavior as a deployment checklist item; verify current configuration before exposing a port |

**Security boundary:** local inference reduces cloud data exposure; it does not sandbox coding agents, validate every model artifact, or make a LAN/public endpoint safe by default. No independent security audit is claimed for either product here. Strata's privacy documentation is unusually specific about exceptions such as web tools, external providers, remote images, and tunnels. [[S10]](https://github.com/Niko1221/Strata/blob/main/docs/SAFETY.md)

## 11 — Performance evidence, without apples-to-oranges claims

**No controlled Strata-vs-Magnitude benchmark was run or located in the reviewed primary sources.** The following figures should be used to design a test, not to crown a winner.

| Published result | Conditions | What it supports |
| --- | --- | --- |
| **Strata:** Qwen3.8-Flash-Next Q2_0, RTX 5070 12 GB, Ryzen 5 7600, 64 GB RAM, Windows, engine 0.1.26: 81.8 output tok/s at 32K and 76.2 at 64K; 2,171 / 2,126 prompt tok/s | Project measurement with MTP enabled; one code-agent prompt per length, 256 generated tokens | Evidence that this documented path was measured; not a current-release or cross-engine guarantee [[S11]](https://github.com/Niko1221/Strata/blob/main/docs/DETAILS.md#speed-measured) |
| **Magnitude:** Qwen3.6-35B-A3B 4-bit, 64K, no speculative decoding, Mac M4 Pro 48 GB: llama.cpp 30 → Magnitude 57 decode tok/s | Founders' Launch HN report; +9% prefill and 28% less memory/agent also reported | Vendor-reported evidence against llama.cpp on one Apple configuration [[S12]](https://news.ycombinator.com/item?id=49911995) |
| **Magnitude:** same model/context on DGX Spark: 49 → 58 decode tok/s | Same source; +23% prefill and 27% less memory/agent reported | Vendor-reported CUDA evidence, not a Strata comparison |

A valid evaluation must pin commit/release, model bytes/quantization, prompt corpus, context length, draft settings, cache temperature, concurrency, power/thermal state, and memory headroom. Report **TTFT, prefill tok/s, decode tok/s, p50/p95 latency, tokens/joule if relevant, RSS/VRAM/SSD traffic, and output agreement/quality**.

## 12 — Strata: strengths & weaknesses

| Strengths | Weaknesses / adoption risks |
| --- | --- |
| Clear whole-machine design for running supported large sparse models beyond VRAM capacity | Best-documented mechanisms are model-family-specific; do not generalize flagship results to every model |
| Explicit support guides for a broad set of consumer GPUs, including older generations | Large models still demand substantial RAM, SSD capacity/bandwidth, and setup time |
| CPU computation of missed experts can overlap GPU work rather than making offload purely sequential | Low-memory spills can be much slower; cache policy depends on workload and hardware balance |
| Detailed controls for KV precision/streaming, expert residency, speculation, parallelism, and access | Many interacting switches and model/backend defaults increase operational complexity |
| Desktop + terminal + local API makes one engine useful to interactive users and coding agents | Polyglot native/Python/Node/Tauri stack raises build and integration-test surface |
| MIT code license and unusually detailed privacy/update documentation | Published numbers are predominantly project/community measurements; independent reproduction still matters |

**Unique selling point:** not merely “local AI,” but an opinionated, measured path for very large supported MoE models on machines whose GPU could never hold the whole model.

## 13 — Magnitude: strengths & weaknesses

| Strengths | Weaknesses / adoption risks |
| --- | --- |
| Seismic makes hardware-specific implementation selection a core architectural capability | A custom language/compiler/runtime is a large correctness and maintenance surface |
| Explicit separation of engine policy, logical state, generation, transport, and numerical execution | Architecture contracts describe intent; actual support still depends on implementation and device qualification |
| Concurrent agents are a founding design constraint, not an afterthought | Multi-agent benefits may not matter to a user running one short chat at a time |
| Dynamic memory, shared prefixes, on-demand loading, and idle shutdown suit a workstation shared with other apps | Cold-tier prefetch, tuning caches, and lifecycle behavior add states users need to observe and troubleshoot |
| Broad backend model with documented floors, CPU fallback, and typed discovery failure | “Any hardware” is too broad as a procurement assumption; some paths are explicitly pending conformance |
| Apache-2.0 code, Rust workspace, structured measurement tooling | Supported-family scope is narrower than a claim of arbitrary model support; published comparisons are chiefly against llama.cpp |

**Unique selling point:** a self-optimizing local inference stack aimed at the working pattern of agents—long contexts, several sessions, reusable prefixes, and a computer that must remain usable for other work.

## 14 — Creators, inspiration & motivation

| Project | What primary sources actually establish | What should **not** be inferred |
| --- | --- | --- |
| **Strata** | Official docs emphasize powerful AI on personal computers, free/open use, no account, broad consumer hardware, and keeping local AI accessible. Sponsorship supports development/hardware testing. | A specific personal “origin story” was not found in reviewed first-party material; third-party anecdotes are not presented as fact |
| **Magnitude** | Founders Anders and Tom say their earlier open-source browser agent made them want local models, but existing engines did not fit long, concurrent local agent sessions. This directly motivated dynamic memory, tuning, and hybrid paged attention. [[S12]](https://news.ycombinator.com/item?id=49911995) | Do not reduce the motivation to a generic privacy mission; the first-person account is primarily agent workload + performance |
| **oMLX** | The author says existing servers forced a choice between convenience and control; pinned models, on-demand swapping, context limits, menu-bar management, and reusable KV across changing context motivated the project. [[S13]](https://github.com/jundot/omlx#readme) | It is not merely an MLX wrapper; the repository documents substantial subsequent architecture and product work |
| **llama-cpp-rs** | Its README states the explicit goal of staying current with llama.cpp, remaining close to raw bindings, and not following semver meaningfully. Utility AI describes it as part of its LLM infrastructure. | Ergonomic stability and complete Rust safety are explicit non-goals, not hidden features |
| **vLLM** | UC Berkeley's launch post identifies KV fragmentation/over-reservation as the serving bottleneck and names OS virtual memory/paging as PagedAttention's inspiration. | Its original throughput figures are historical results, not timeless superiority claims |

## 15 — Reference lens: oMLX

oMLX is the strongest alternative when **Apple Silicon operations and cache persistence** matter more than cross-platform coverage.

- **Architecture:** FastAPI server; engine pool for LLM/VLM/embedding/reranker/decision models; continuous batching through MLX; block-based paged cache with prefix sharing and copy-on-write; hot RAM and cold SSD KV tiers.
- **Implementation evidence:** its cache interface defines fetch/store/evict/clear/stats contracts for prefix, paged, VLM, and SSD cache implementations. [[S14]](https://github.com/jundot/omlx/blob/main/omlx/cache/interface.py)
- **Product depth:** native Swift/SwiftUI menu-bar app, offline-vendored web admin, model downloader, per-model TTL/pinning/LRU, profiles, benchmarks, chat, usage history, and one-click integrations.
- **Operational strengths:** API-key enforcement for non-loopback binds, optional TLS, embeddings/rerank/transcription endpoints, and experimental multi-Mac/prefill acceleration paths.
- **Weaknesses:** macOS 15 + Apple Silicon focus; native custom kernels may require full Xcode for source builds; some families have slower fallbacks without them; distributed features are experimental and carry their own security/validation requirements.

**Niche:** a Mac-centric local model control plane. It is more appropriate than vLLM for many single-Mac workflows and broader operationally than a simple chat front end, but it is not a cross-platform replacement for Strata or Magnitude.

## 16 — Reference lens: vLLM

vLLM is the reference point for **scheduled, distributed, high-throughput serving**, not primarily for a novice desktop application.

- **Core innovation:** PagedAttention stores KV in non-contiguous blocks, reducing fragmentation and enabling block sharing/copy-on-write. The original post reports under 4% memory waste in its setting and explains the OS-paging analogy. [[S15]](https://blog.vllm.ai/2023/06/20/vllm.html)
- **Current breadth:** continuous batching, chunked prefill, prefix caching, CUDA/HIP graphs, many quantization paths, optimized attention/GEMM/MoE kernels, speculative decoding, disaggregated prefill/decode/encode, structured output, tool/reasoning parsers, and multiple parallelism strategies.
- **Implementation evidence:** the V1 scheduler coordinates running/waiting requests, token budgets, KV cache/connectors, structured outputs, distributed transfers, speculative metrics, and multimodal budgets. [[S16]](https://github.com/vllm-project/vllm/blob/main/vllm/v1/core/sched/scheduler.py)
- **Strengths:** 200+ documented model architectures, extensive hardware/plugin ecosystem, OpenAI/Anthropic/gRPC surfaces, and a large research/industry contributor base.
- **Weaknesses for this comparison:** substantially more deployment and tuning surface than a desktop appliance; best value appears with serving load and accelerator resources; not a like-for-like benchmark target for a single local coding session.

**Niche:** production and research serving where utilization, fairness, scale-out, and model breadth outweigh one-click desktop simplicity.

## 17 — Reference lens: llama-cpp-rs

The requested `dialai-ca/llama-cpp-rs` repository presents the `llama-cpp-2` / `llama-cpp-sys-2` project; its crate metadata links to `utilityai/llama-cpp-rs`. The crate manifest inspected here is version 0.1.162, Rust 2021, dual-licensed MIT/Apache-2.0. [[S17]](https://github.com/utilityai/llama-cpp-rs/blob/main/llama-cpp-2/Cargo.toml)

- **What it provides:** Rust wrappers close to llama.cpp, bindgen-generated sys bindings, model/context/batch/sampling/token APIs, typed error enums, backend feature flags, examples, and optional multimodal/grammar functionality.
- **Backend surface:** Cargo features include CUDA, Metal, Vulkan, OpenCL, ROCm, OpenMP, WebGPU, dynamic backends, and others, subject to llama.cpp and host toolchain support.
- **Strengths:** follows upstream closely, makes native capability available inside Rust, exposes concrete error types, and avoids hiding llama.cpp behind an opinionated server abstraction.
- **Weaknesses:** the project explicitly says it is not fully safe, undefined behavior remains possible through misuse, the API is not simple, semver stability is not meaningful, testing is described as a work in progress, and bindgen requires Clang.
- **Implementation evidence:** `lib.rs` documents the close-wrapper philosophy and contains typed decode/encode/load errors plus unsafe FFI boundaries. [[S18]](https://github.com/utilityai/llama-cpp-rs/blob/main/llama-cpp-2/src/lib.rs)

**Niche:** Rust systems developers building their own application around llama.cpp—not users seeking a polished local AI product.

## 18 — Intended users & real usage

| User / job | Best first candidate | Why |
| --- | --- | --- |
| Privacy-conscious enthusiast running a documented large MoE on a gaming PC | **Strata** | Model packs, hardware guides, desktop/terminal paths, whole-machine execution |
| Developer running several coding agents with long, shared contexts | **Magnitude** | Founding workload, dynamic memory, prefix sharing, automatic lifecycle |
| Mac power user managing many local model types and persistent sessions | **oMLX** | Menu-bar/admin operations, tiered persistent KV, multi-model controls |
| ML platform team serving many requests or distributed accelerators | **vLLM** | Scheduling, parallelism, model breadth, production serving interfaces |
| Rust developer embedding local inference in their own binary | **llama-cpp-rs** | Direct llama.cpp access with Rust wrappers and explicit FFI control |
| Non-technical user who wants “any model instantly” | **None unconditionally** | Hardware, model family, quantization, download size, and quality constraints remain real |

Typical usage for Strata/Magnitude is: install → assess hardware → download a supported model/quant → load/tune → connect an agent through a local API → monitor memory/latency → test on real prompts. “Local” removes per-token cloud dependency after acquisition; it does not remove model-license, update, storage, or endpoint-security responsibilities.

## 19 — Decision guide

1. **Start with the workload, not the brand.** One interactive session, several agents, embeddings/reranking, multimodal input, and high-throughput serving stress different subsystems.
2. **Filter by exact model and hardware.** Confirm family, quantization, context length, backend, OS/driver, and whether the path has actually been qualified on a physical device.
3. **Use Strata as the first candidate** when its documented pack exactly matches the target and model reach/older GPU support/manual memory control dominate.
4. **Use Magnitude as the first candidate** when concurrent local agents and automatic per-device optimization dominate and the target family/backend is qualified.
5. **Do not force the two lead products into every niche.** Pick oMLX for Mac operations, vLLM for serving scale, or llama-cpp-rs for Rust embedding when those are the actual requirements.
6. **Benchmark before standardizing.** Run both lead products on the same model bytes if their paths permit; otherwise compare end-to-end task outcomes while clearly acknowledging different quantization/model conditions.

**Recommended procurement posture:** shortlist, reproduce, measure, then adopt. Do not convert project-published peak figures into an enterprise SLA without independent tests and failure-path evaluation.

## 20 — Evaluation & due-diligence checklist

| Test | Pass condition to define before testing |
| --- | --- |
| Installation & recovery | Clean install, interrupted/resumed download, hash/signature verification, rollback, offline restart |
| Correctness | Task-specific quality suite, tool-call validity, structured output, long-context retrieval, regression corpus |
| Performance | Cold/warm TTFT, prefill/decode, p50/p95 under realistic concurrency, cache-hit reporting, thermal steady state |
| Resource behavior | Peak RAM/VRAM/SSD use, read volume, idle release, other-app responsiveness, OOM behavior |
| Reliability | Client disconnect, cancellation, malformed request, full disk, model load failure, process crash/restart |
| Security | Loopback default, authentication on every non-local bind, TLS where needed, secret handling, agent/tool permissions |
| Licensing | Application code, native dependencies, model weights, quant conversions, and redistributed kernels reviewed separately |
| Operability | Actionable logs/metrics, support channel, release cadence, upgrade compatibility, reproducible benchmark protocol |

The most revealing test is often not a short prompt: use a **long, tool-heavy, multi-turn agent session**, then add a second session and repeat after a process restart.

## 21 — Final assessment

**Strata and Magnitude converge on the same destination—larger open models on personal hardware—but take different engineering routes.**

- Strata is the more explicitly **model-and-memory-path-oriented** proposition in the reviewed material: adaptive expert placement, CPU/GPU cooperation, model-specific formats, long-context controls, and extensive hardware/model guides.
- Magnitude is the more explicitly **compiler-and-agent-runtime-oriented** proposition: Seismic candidate selection, strong ownership boundaries, dynamic shared state, and automatic lifecycle for concurrent agents.
- Strata's risk is assuming its best-supported path generalizes; Magnitude's risk is assuming architectural breadth equals qualified breadth. Both risks are manageable through exact-path testing.
- oMLX, llama-cpp-rs, and vLLM are not runners-up. Each is the right answer in a distinct niche.

**Confidence in category and architecture comparison: high by source inspection. Confidence in either product being faster/better for your workload: deliberately unassigned until a controlled local benchmark exists.**

## 22 — Primary source ledger

- **[S1 — Strata: How it works](https://github.com/Niko1221/Strata/blob/main/docs/HOW_IT_WORKS.md)** — memory roles, CPU/GPU expert execution, speculation, long-context design.
- **[S2 — Strata adaptive cache policy test](https://github.com/Niko1221/Strata/blob/main/engine/src/core/adapt_coverage_rules_test.cpp)** — representative engine implementation/test evidence.
- **[S3 — Strata technical repository guide](https://github.com/Niko1221/Strata/blob/main/AGENTS.md)** — app/terminal/engine boundaries, compatibility, test commands.
- **[S4 — Magnitude inference workspace](https://github.com/magnitudedev/magnitude/blob/main/inference/README.md)** and **[Cargo workspace](https://github.com/magnitudedev/magnitude/blob/main/inference/Cargo.toml)** — ownership and component layout.
- **[S5 — Seismic architecture](https://github.com/magnitudedev/magnitude/blob/main/inference/docs/seismic/overview.md)** — candidate selection and limits of optimality claims.
- **[S6 — Magnitude engine contracts](https://github.com/magnitudedev/magnitude/blob/main/inference/docs/engine/overview.md)** — request lifecycle, scheduling, state, failure boundaries.
- **[S7 — Magnitude measurement policy](https://github.com/magnitudedev/magnitude/blob/main/inference/AGENTS.md)** — `mrig`, correctness-first and A/B measurement rules.
- **[S8 — Strata hardware and model overview](https://github.com/Niko1221/Strata#hardware)** — documented hardware families and product surfaces.
- **[S9 — Magnitude compatibility](https://github.com/magnitudedev/magnitude/blob/main/inference/docs/compatibility.md)** — backend floors, exclusions, and pending conformance.
- **[S10 — Strata privacy/safety](https://github.com/Niko1221/Strata/blob/main/docs/SAFETY.md)** — network activity, verification, local data boundaries.

## 23 — Primary source ledger, continued

- **[S11 — Strata measured speed and conditions](https://github.com/Niko1221/Strata/blob/main/docs/DETAILS.md#speed-measured)** — project-published benchmark data and caveats.
- **[S12 — Magnitude founders' Launch HN](https://news.ycombinator.com/item?id=49911995)** — first-person motivation, design priorities, and vendor-reported benchmarks.
- **[S13 — oMLX README](https://github.com/jundot/omlx#readme)** — first-person rationale, architecture, compatibility, API, and operations.
- **[S14 — oMLX cache interface](https://github.com/jundot/omlx/blob/main/omlx/cache/interface.py)** — representative cache abstraction evidence.
- **[S15 — vLLM launch article](https://blog.vllm.ai/2023/06/20/vllm.html)** — PagedAttention motivation and historical measurements.
- **[S16 — vLLM V1 scheduler](https://github.com/vllm-project/vllm/blob/main/vllm/v1/core/sched/scheduler.py)** — representative scheduler implementation evidence.
- **[S17 — llama-cpp-2 manifest](https://github.com/utilityai/llama-cpp-rs/blob/main/llama-cpp-2/Cargo.toml)** — crate version, license, features, and dependencies.
- **[S18 — llama-cpp-2 library root](https://github.com/utilityai/llama-cpp-rs/blob/main/llama-cpp-2/src/lib.rs)** and **[project README](https://github.com/utilityai/llama-cpp-rs#readme)** — close-binding philosophy, typed errors, safety limitations.
- **[vLLM project README](https://github.com/vllm-project/vllm#readme)** — current feature/model/hardware scope.
- **[Magnitude product README](https://github.com/magnitudedev/magnitude#readme)** — current tiered-memory, agent, privacy, and installation claims.

**Source hygiene:** dynamic repository content can change after this review. Re-check linked files and release-specific compatibility before making a deployment decision. No citations in this report are based on fabricated execution, private benchmarks, or guessed creator intent.
