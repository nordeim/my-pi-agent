# The LLM Inference Landscape

A comparative study of five open-source projects, from local inference on personal hardware to distributed model serving.

## Five projects, three decisions

Start with what you want to own: a working local setup, an inference loop inside your product, or a shared service.

### Local applications

**Strata** starts with a catalog of model packs and hardware guides. **Magnitude** starts with machine profiling and connections to agents. **oMLX** turns an Apple Silicon Mac into a managed model server. All three let a user start without writing a decoding loop.

### Embedded inference

**llama-cpp-rs** gives Rust developers control over llama.cpp inside a process. You ship the application, model policy and interface. It belongs on the shortlist when embedding matters more than a ready-made endpoint.

### Shared infrastructure

**vLLM** provides a library and serving runtime with explicit scheduling and distributed execution options. Try it first when the question is how to meet a latency target for many simultaneous requests, rather than how to fit one download on a laptop.

## Strata

A guided route from a supported computer to local chat, coding and image workflows.

### Origin and audience

[Niko1221’s project](https://github.com/Niko1221/Strata) frames its goal as running powerful AI on your own computer. The desktop app and terminal workflow suit enthusiasts and developers who want guidance on which model fits. This is a published product goal, not a claim about personal inspiration.

### How it works

The [Q4 Lite tier planner](https://github.com/Niko1221/Strata/blob/69332f62ec804194c8c32070e49c8bf4610a96a8/engine/src/q4lite/q4_tier.cpp) tries an expert profile, then a rank map, then expert ID order. A separate [multi-GPU planner](https://github.com/Niko1221/Strata/blob/69332f62ec804194c8c32070e49c8bf4610a96a8/engine/src/mgpu/placement.cpp) considers capacity and links between devices. These are specific paths, not promises about every model.

### Strength and tradeoff

The [model guide](https://github.com/Niko1221/Strata/blob/69332f62ec804194c8c32070e49c8bf4610a96a8/docs/MODELS.md) connects pack choices to memory budgets. The cost is a compatibility check for each model, quantization and backend. A pack that starts with overflow to RAM or SSD may still respond too slowly for interactive use.

## Magnitude

A local engine that tries to keep large, sparse models usable on the machine you already own.

### Origin and audience

[The maintainers](https://github.com/magnitudedev/magnitude#why-magnitude) emphasize everyday hardware, automatic tuning and concurrent agents. The natural user has an existing coding agent and wants to change its inference backend without managing a collection of device flags.

### How it works

In a mixture-of-experts model, a router selects a subset of weights for each token. Magnitude spreads experts across device memory, RAM and storage. Its [prefetcher](https://github.com/magnitudedev/magnitude/blob/f1e2e34d6b787a987f70d9107f4035705c4cb301/inference/engine/executor/src/experts/watcher/prefetch.rs) separates demand reads from speculative reads. The [bank cache](https://github.com/magnitudedev/magnitude/blob/f1e2e34d6b787a987f70d9107f4035705c4cb301/inference/engine/executor/src/experts/bank/cache.rs) accounts for reclaimable storage.

### Strength and tradeoff

Desktop, CLI and Docker entry points give users room to move from experiments to a local endpoint. Correct predictions can hide storage latency. Misses can stall generation, and a dense model offers less opportunity for selective expert loading. Verify the GGUF family and active working set first.

## oMLX

A Mac-first model server for people who repeatedly send long prompts or switch between local models.

### Origin and audience

[jundot’s acknowledgments](https://github.com/jundot/omlx#acknowledgments) trace oMLX to vllm-mlx v0.1.0 and Apple’s MLX ecosystem. The project explicitly credits vLLM for its block cache design. The menu bar app and dashboard suit Mac developers who also administer their own endpoint.

### How it works

The [scheduler](https://github.com/jundot/omlx/blob/f6a8e03f3b27bf5ef4349d81b8b2b5c7cda52518/omlx/scheduler.py) monitors memory pressure. The [prefix cache](https://github.com/jundot/omlx/blob/f6a8e03f3b27bf5ef4349d81b8b2b5c7cda52518/omlx/cache/prefix_cache.py) identifies reusable prompt state, while the [SSD cache](https://github.com/jundot/omlx/blob/f6a8e03f3b27bf5ef4349d81b8b2b5c7cda52518/omlx/cache/paged_ssd_cache.py) saves and restores blocks. Continuous batching lets new requests join work in progress.

### Strength and tradeoff

A stable codebase prompt can reuse attention state instead of processing the entire prefix again. Early prompt changes reduce that benefit. Budget space for persisted blocks, protect the cache directory and check unified memory pressure. The main Mac installation is a poor match for a mixed GPU fleet.

## llama-cpp-rs

A Rust integration layer for teams that need to own the model lifecycle and token stream.

### Origin and audience

[The repository](https://github.com/dialai-ca/llama-cpp-rs) names a specific motivation: staying close to changes in llama.cpp. The authors explicitly caution against relying on semantic versioning. This favors Rust product engineers who can test native builds and absorb API changes.

### How it works

The workspace pairs low-level llama-cpp-sys-2 bindings with the llama-cpp-2 wrapper. The [simple example](https://github.com/dialai-ca/llama-cpp-rs/blob/fb453e222eb4be31d09e9908af2e3124495bcc3e/examples/simple/src/main.rs) fills a batch, decodes the prompt, samples a token and feeds it back. The [context wrapper](https://github.com/dialai-ca/llama-cpp-rs/blob/fb453e222eb4be31d09e9908af2e3124495bcc3e/llama-cpp-2/src/context.rs) requires mutable access to decode and returns a typed error.

### Strength and tradeoff

An offline editor can stream tokens directly without a separate HTTP service. In exchange, its authors own cancellation, queueing, context limits and native packaging. Pin the crate and native revision together, and exercise each target backend in CI. Rust wrappers do not remove native runtime risks.

## vLLM

An inference library and server designed around high request throughput and efficient use of accelerator memory.

### Origin and audience

The project began at UC Berkeley’s Sky Computing Lab. The [original announcement](https://blog.vllm.ai/2023/06/20/vllm.html) describes how virtual memory and paging inspired PagedAttention to reduce waste from growing attention caches. Platform teams and researchers can use it for online serving or offline generation.

### How it works

The V1 [scheduler](https://github.com/vllm-project/vllm/blob/640494691105186c785f5d8839e9903379a0d2d1/vllm/v1/core/sched/scheduler.py) assigns token work by tracking how far each request has progressed. The [KV manager](https://github.com/vllm-project/vllm/blob/640494691105186c785f5d8839e9903379a0d2d1/vllm/v1/core/kv_cache_manager.py) looks up full computed blocks and allocates slots. Chunked prompt processing and decoding can share a scheduling budget.

### Strength and tradeoff

[Parallel execution options](https://github.com/vllm-project/vllm#about) include tensor, pipeline, data and expert parallelism. That flexibility adds choices about interconnects, replicas and backend compatibility. Serving many users efficiently does not guarantee the shortest response for one local session.

## What moves through memory?

Model weights and conversation state compete for space. Moving them solves two different problems.

### Weights: can the model fit?

Strata’s expert ordering and Magnitude’s anticipatory reads concern parameters used to compute an answer. Imagine a model with hundreds of experts but only a few active per token. Keeping frequent experts close can lower the amount read from slower tiers. A new workload may change that distribution.

### State: can work be reused?

Attention key and value tensors, or KV, represent tokens already processed. oMLX can restore cached prefix blocks from SSD. vLLM manages block allocation and reuse across requests. These techniques can reduce repeated prompt processing but do not by themselves make oversized weights fit.

### Control: who sets the policy?

llama-cpp-rs exposes the native runtime to the host application. The developer decides when to create, reuse or discard a context. The distinction above describes each project’s emphasis, not exclusive capabilities: Magnitude also documents shared prefix caching, for example.

## Choosing a local runtime

The closest comparison is Strata versus Magnitude. On Apple Silicon, oMLX adds a third option with a different priority.

### Strata or Magnitude?

Choose Strata when the exact model pack and device have a documented path and you value guided selection. Try Magnitude first when you have a supported GGUF, want machine-specific tuning and need to connect several agents. Test both on the same prompt trace before buying faster storage.

### Strata or oMLX?

For a PC and Mac household, Strata offers a common workflow across supported devices. For a dedicated Mac running several models, oMLX puts model settings, concurrency and cache management in one dashboard. Check whether equivalent model conversions exist before comparing outputs.

### Magnitude or oMLX?

If the obstacle is storing sparse weights, investigate Magnitude’s expert tiers. If the model fits but the agent keeps rereading the same files, test oMLX’s warm prefix performance. Compare a fresh session as well as the fifth turn of a conversation.

## Embedding or serving?

The process boundary determines who handles failures, resource limits and upgrades.

### Rust app versus local endpoint

llama-cpp-rs removes the need for an application-to-server protocol. A native failure can affect the host process. Strata, Magnitude or oMLX can instead expose a separately managed endpoint, simplifying client updates but introducing service discovery, timeouts and restart behavior.

### Local endpoint versus vLLM

A Mac team can share an oMLX instance, and Strata or Magnitude can power a workstation API. Start evaluating vLLM when queues build up or the deployment requires explicit parallelism across devices. Measure the effect of cross-device communication before splitting a model.

### Rust app versus vLLM

Use bindings when distribution as a native application is the requirement. Use a service when many clients should share model capacity. A Rust client can call vLLM without linking llama.cpp; maintaining both runtimes only makes sense if an offline fallback is valuable.

## Deployment constraints

Treat platform support as a starting point. A specific model, format and backend must work together.

### Workstations

[Strata](https://github.com/Niko1221/Strata#hardware) lists selected NVIDIA, AMD and Intel hardware on Windows or Linux, plus Apple Silicon. [Magnitude](https://github.com/magnitudedev/magnitude#faq) also advertises CPU-only use. [oMLX](https://github.com/jundot/omlx#install) centers on Apple Silicon and macOS. Its experimental multi-Mac paths deserve separate evaluation.

### Builds and fleets

For [llama-cpp-2](https://github.com/dialai-ca/llama-cpp-rs/blob/fb453e222eb4be31d09e9908af2e3124495bcc3e/llama-cpp-2/Cargo.toml), check feature flags, native tools and the linked llama.cpp version. For [vLLM](https://github.com/vllm-project/vllm), qualify the driver, kernels, quantization and parallel layout as a unit. A plugin listing is not evidence of feature parity.

### Licensing

Strata lists MIT. Magnitude, oMLX and [vLLM](https://github.com/vllm-project/vllm/blob/640494691105186c785f5d8839e9903379a0d2d1/LICENSE) list Apache 2.0. The llama-cpp-2 manifest offers MIT or Apache 2.0. Review model weights, bundled components and redistribution obligations separately before shipping.

## Integration and privacy

An API that accepts a request may still interpret the conversation differently.

### Client compatibility

Strata, oMLX and vLLM document OpenAI and Anthropic interfaces. Magnitude documents an OpenAI-compatible endpoint and agent integrations. With llama-cpp-rs the host defines the contract. Replay tool calls, structured output, streamed deltas and stop conditions rather than testing plain text alone.

### Local data boundaries

Local inference does not constrain external tools, remote model downloads or client telemetry. Trace what the agent sends, limit filesystem permissions and avoid retaining prompts in logs. Include persisted KV blocks and backups in the deletion policy, especially on shared Macs.

### Service operations

Before sharing an endpoint, restrict network access, authenticate callers and bound request sizes and concurrency. Test cancellation, memory exhaustion and recovery after a failed model load. These are deployment recommendations, not findings about upstream defaults.

## A fair performance test

No speed ranking follows from these repositories alone. The right experiment depends on the bottleneck.

### Establish a baseline

Record the exact revision, hardware, power mode, model, tokenizer, template, precision and context limit. Use the same weights where supported. If conversion is unavoidable, evaluate answer quality separately and label the comparison as end-to-end rather than engine-only.

### Replay real work

Run a short chat, a long coding prompt with shared initial tokens and a burst of unrelated requests. Split cold starts from warm cache runs. Vary concurrency and prefix length independently. For Rust, measure in-process decoding separately from any HTTP wrapper.

### Report the distribution

Publish sample counts, median and p95 time to first token, inter-token delay, total output tokens per second, peak memory, disk reads, failures and cost per completed task. Reject configurations that miss the quality or latency target, even if aggregate throughput looks attractive.

## Recommendations

Choose the smallest system that meets the measured requirement and leaves you with an acceptable maintenance burden.

### For a personal machine

Start with **Strata** for a documented pack and guided local use. Start with **Magnitude** for existing agents and sparse models under memory pressure. On a dedicated Apple Silicon host, try **oMLX** first for repeated long prompts and model administration.

### For a product or platform

Use **llama-cpp-rs** when offline Rust integration is central to the product and your team can maintain native builds. Evaluate **vLLM** for shared serving, especially when scheduling and distributed capacity matter more than desktop setup.

### Evidence and limits

This is a selective source and documentation review, not a full audit or a benchmark. Each project profile links to its repository and pinned implementation examples. Repository landing pages can change. Motivations reflect published accounts; audience fit, risks and recommendations are analysis. No upstream engine was executed for this study.
