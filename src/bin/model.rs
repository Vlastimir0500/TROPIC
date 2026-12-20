//! Projects transaction, storage, bandwidth and CPU costs from measured inputs.
//! Reads results/{summary,sizes}.csv and config/model.json; writes results/model_*.csv.
use pqcbench::model::*;
use std::collections::HashMap;
use std::fmt::Write as _;

fn table(path: &str) -> Vec<HashMap<String, String>> {
    let t = std::fs::read_to_string(path).unwrap_or_else(|e| panic!("{path}: {e}"));
    let mut l = t.lines();
    let h: Vec<&str> = l.next().expect("header").split(',').collect();
    // Quoted text columns come last and are not needed here, so a plain split is enough.
    l.map(|r| {
        h.iter()
            .map(|s| s.to_string())
            .zip(r.split(',').map(str::to_owned))
            .collect()
    })
    .collect()
}

fn main() {
    let c: Config = serde_json::from_str(&std::fs::read_to_string("config/model.json").unwrap())
        .expect("config/model.json");
    let e: serde_json::Value =
        serde_json::from_str(&std::fs::read_to_string("config/experiment.json").unwrap()).unwrap();
    let (sum, sizes) = (table("results/summary.csv"), table("results/sizes.csv"));
    let f = |r: &HashMap<String, String>, k: &str| {
        r[k].parse::<f64>().unwrap_or_else(|_| panic!("{k}"))
    };
    let schemes: Vec<Scheme> = e["primary"]
        .as_object()
        .unwrap()
        .iter()
        .map(|(alg, imp)| {
            let imp = imp.as_str().unwrap();
            let z = sizes
                .iter()
                .find(|r| r["alg"] == *alg && r["imp"] == imp)
                .unwrap_or_else(|| panic!("no sizes for {alg}"));
            let t = sum
                .iter()
                .find(|r| {
                    r["campaign"] == "main"
                        && r["alg"] == *alg
                        && r["imp"] == imp
                        && r["op"] == "verify_wire"
                        && r["msg_len"] == "32"
                })
                .unwrap_or_else(|| panic!("no timing for {alg}"));
            Scheme {
                alg: alg.clone(),
                imp: imp.into(),
                pk: f(z, "pk"),
                sig: f(z, "sig_mean"),
                verify_us: f(t, "mean_us"),
            }
        })
        .collect();

    let mut o = String::from("alg,mode,tps,payload,sigs_per_tx,new_fraction,auth_bytes_per_tx,tx_bytes,auth_share,auth_mbit_s,total_mbit_s,chain_gb_day,chain_gb_month,chain_gb_year,auth_gb_day,auth_gb_year,state_gb_day,state_gb_year,verify_core_s_per_s,cores_required\n");
    for s in &schemes {
        for mode in [KeyMode::Inline, KeyMode::Registered] {
            for &tps in &c.tps {
                for &payload in &c.payload_bytes {
                    for &k in &c.signatures_per_tx {
                        let fr = if mode == KeyMode::Inline {
                            vec![c.default_new_account_fraction]
                        } else {
                            c.new_account_fraction.clone()
                        };
                        for nf in fr {
                            let w = Workload {
                                mode,
                                tps,
                                payload,
                                sigs_per_tx: k,
                                new_fraction: nf,
                            };
                            let p = project(s, &w, &c);
                            let m = if mode == KeyMode::Inline {
                                "inline"
                            } else {
                                "registered"
                            };
                            let nf = if mode == KeyMode::Inline {
                                String::new()
                            } else {
                                nf.to_string()
                            };
                            writeln!(o, "{},{m},{tps},{payload},{k},{nf},{:.6},{:.6},{:.8},{:.6},{:.6},{:.6},{:.6},{:.6},{:.6},{:.6},{:.6},{:.6},{:.8},{}", s.alg,
                                p.auth_bytes_per_tx, p.tx_bytes, p.auth_share, p.auth_mbit_s, p.total_mbit_s, p.chain_gb_day, p.chain_gb_month,
                                p.chain_gb_year, p.auth_gb_day, p.auth_gb_year, p.state_gb_day, p.state_gb_year, p.verify_core_seconds_per_s, p.cores_required).unwrap();
                        }
                    }
                }
            }
        }
    }
    std::fs::write("results/model_projections.csv", o).unwrap();

    let mut o = String::from("alg,mode,block_bytes,interval_s,tx_by_size,tx_by_cpu,tx_per_block,tps,binding,auth_share_of_block\n");
    let mut k = String::from("alg,pk,signatures,amortised_key_bytes,inline_key_bytes\n");
    let mut b = String::from("alg,pk,sig,verify_us,break_even_chain,break_even_chain_and_state\n");
    for s in &schemes {
        for mode in [KeyMode::Inline, KeyMode::Registered] {
            for &bb in &c.block_bytes {
                for &iv in &c.block_interval_s {
                    let w = Workload {
                        mode,
                        tps: 0.0,
                        payload: c.default_payload_bytes,
                        sigs_per_tx: 1.0,
                        new_fraction: c.default_new_account_fraction,
                    };
                    let l = block_limits(s, &w, &c, bb, iv);
                    writeln!(
                        o,
                        "{},{},{bb},{iv},{},{},{},{:.4},{},{:.6}",
                        s.alg,
                        if mode == KeyMode::Inline {
                            "inline"
                        } else {
                            "registered"
                        },
                        l.tx_by_size,
                        l.tx_by_cpu,
                        l.tx_per_block,
                        l.tps,
                        l.binding,
                        l.auth_share_of_block
                    )
                    .unwrap();
                }
            }
        }
        for n in [1.0, 2.0, 3.0, 5.0, 10.0, 20.0, 50.0, 100.0, 1000.0] {
            writeln!(
                k,
                "{},{},{n},{:.6},{}",
                s.alg,
                s.pk,
                amortised_key_bytes(s.pk, n, &c),
                s.pk
            )
            .unwrap();
        }
        let g = |st| break_even_signatures(s.pk, &c, st).map_or(String::new(), |v| v.to_string());
        writeln!(
            b,
            "{},{},{:.4},{:.6},{},{}",
            s.alg,
            s.pk,
            s.sig,
            s.verify_us,
            g(false),
            g(true)
        )
        .unwrap();
    }
    std::fs::write("results/model_blocks.csv", o).unwrap();
    std::fs::write("results/model_amortised.csv", k).unwrap();
    std::fs::write("results/model_inputs.csv", b).unwrap();
    println!("projected {} schemes", schemes.len());
}
