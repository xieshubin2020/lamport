//! Compare entire outcomes for tab-separated requests. Install this example in each checkout.
use lamport_core::cost::placement::Mode;
use lamport_core::cost::search::{SplitSpace, Stages, TtftLimit};
use lamport_core::cost::{Calib, CostModel, Inventory, Plan, State};
use lamport_core::engine::{Engine, EngineLaunch, LaunchOptions};
use lamport_core::machine::{Machine, NumFormat, TopologyLevel};
use lamport_core::model::{ModelSpec, facts::CheckpointFacts};
use lamport_core::plan::{PlanIr, Provenance, Workload};
use lamport_core::profile::EngineTarget;
use lamport_core::units::{BytesPerS, Nanos};
use sha2::{Digest, Sha256};
use std::fmt::Write as _;
use std::io::{self, BufRead, Write};
use std::path::Path;

fn main() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    for line in io::stdin().lock().lines().map_while(Result::ok) {
        let fields: Vec<_> = line.split_whitespace().collect();
        let [
            id,
            name,
            machine,
            nodes,
            weight,
            kind,
            partition,
            batch,
            context,
            max_pp,
            tie,
            prune,
            ttft,
        ] = fields.as_slice()
        else {
            panic!("bad row {line}")
        };
        let config = root.join("models").join(name).join("config.json");
        let model = ModelSpec::from_hf_config_path(&config).unwrap();
        let inv = Inventory::from_spec(&model);
        let mut m = Machine::load(root.join(format!("machines/{machine}.yaml")))
            .unwrap()
            .machine;
        let nodes: u32 = nodes.parse().unwrap();
        if nodes > 1 {
            m.topology.push(TopologyLevel {
                level: "cluster".into(),
                devices: nodes,
                bytes_per_s: BytesPerS(50e9),
                hop_ns: Nanos(5000.0),
                shared: false,
                link_bytes_per_s: None,
                source: None,
            });
            m.device_count *= nodes;
        }
        let cm = CostModel::new(&inv, &m, Calib::default());
        let mode = match *kind {
            "hal" => Mode::Hal,
            "engine" => Mode::Engine,
            _ => panic!("mode"),
        };
        let weight_format = match *weight {
            "bf16" => NumFormat::Bf16,
            "fp8" => NumFormat::Fp8,
            _ => panic!("weight"),
        };
        let base = Plan {
            weight_format,
            kv_format: NumFormat::Bf16,
            ..Plan::default()
        };
        let batch: usize = batch.parse().unwrap();
        let ctx: f64 = context.parse().unwrap();
        let st = State {
            contexts: vec![ctx; batch],
            ..State::default()
        };
        let stages = match *partition {
            "even" => Stages::Even,
            "rebalance" => Stages::Rebalanced,
            "exact" => Stages::Exact,
            _ => panic!("stages"),
        };
        let pp: u32 = max_pp.parse().unwrap();
        let space = SplitSpace {
            groups: vec![1, 2, 4],
            stages,
            max_pp: (pp > 0).then_some(pp),
            ..SplitSpace::new(m.device_count)
        };
        let target: f64 = ttft.parse().unwrap();
        let limit = (target > 0.0).then_some(TtftLimit {
            target_s: target,
            prompt_tokens: ctx as u64,
            images: 0.0,
        });
        let result = cm.search_within(
            &base,
            &st,
            &space,
            mode,
            *prune == "1",
            tie.parse().unwrap(),
            limit,
        );
        // Debug includes full plans, ordered ties, costs, solver gaps and counters.
        // Rust's finite f64 debug values round trip, including signed zero.
        let mut record = format!("{result:?}");
        let mut summary = "error".to_owned();
        if let Ok(s) = &result {
            let status = if s.best.is_some() { "plan" } else { "none" };
            summary = format!(
                "{status}\t{}\t{}\t{}\t{}",
                s.candidates,
                s.placed,
                s.pruned,
                s.ties.len()
            );
            for p in s.best.iter().chain(&s.ties) {
                let provenance = Provenance {
                    lamport_version: env!("CARGO_PKG_VERSION").into(),
                    machine: (*machine).into(),
                    machine_sha256: "audit".into(),
                    model: (*name).into(),
                    config_sha256: "audit".into(),
                    calibration: "uncalibrated".into(),
                    engine: None,
                    workload: Workload {
                        concurrency: batch as u32,
                        mean_context: ctx,
                        tpot_target_s: None,
                        file_sha256: None,
                    },
                    split_space: None,
                    bound: None,
                };
                let ir = PlanIr::build(&cm, &p.plan, &p.step, provenance).unwrap();
                write!(
                    record,
                    "\n{:016x} {:016x} {ir:?}",
                    p.objective_s.to_bits(),
                    p.mip_gap.to_bits()
                )
                .unwrap();
                let facts = CheckpointFacts::from_hf_config_path(&config).unwrap();
                for engine in [Engine::Vllm, Engine::Sglang] {
                    let target = EngineTarget::new(engine, &model, facts.clone());
                    let launch =
                        EngineLaunch::build(&cm, &p.plan, &ir, &target, &LaunchOptions::default());
                    write!(record, "\n{launch:?}").unwrap();
                }
            }
        }
        if std::env::var_os("DUMP_RESULTS").is_some() {
            eprintln!("{line}\n{record}");
        }
        let hash = hex::encode(Sha256::digest(record.as_bytes()));
        println!("{id}\t{hash}\t{summary}");
        io::stdout().flush().unwrap();
    }
}
