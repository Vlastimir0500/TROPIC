# Annotated bibliography

Accessed 20 December 2026 unless stated. Full entries: `reports/references.bib`. "Read" says how much of the source was consulted; nothing is cited for a claim that was not checked in the source.

## Published standards

| Source | Relevant content | Read |
|---|---|---|
| NIST, **FIPS 204**, Module-Lattice-Based Digital Signature Standard, 13 Aug 2024. doi:10.6028/NIST.FIPS.204 | ML-DSA-44/65/87; key and signature lengths; categories 2, 3, 5 | Publication page, parameter tables via ACVP vectors |
| NIST, **FIPS 205**, Stateless Hash-Based Digital Signature Standard, 13 Aug 2024. doi:10.6028/NIST.FIPS.205 | SLH-DSA parameter sets; 7,856- and 17,088-byte signatures for 128s/128f | Publication page, vectors |
| NIST, **FIPS 186-5**, Digital Signature Standard, 3 Feb 2023. doi:10.6028/NIST.FIPS.186-5 | ECDSA and EdDSA | Publication page |
| Josefsson, Liusvaara, **RFC 8032**, Jan 2017. doi:10.17487/RFC8032 | Ed25519; test vectors used in `tests/kat.rs` | Sections used |
| Pornin, **RFC 6979**, Aug 2013. doi:10.17487/RFC6979 | Deterministic ECDSA; P-256 vectors used in `tests/kat.rs` | Sections used |
| Moody, Perlner, Regenscheid, Robinson, Cooper, **NIST IR 8547**, Oct 2026. doi:10.6028/NIST.IR.8547 | Transition timeline; states that NIST "is developing a FIPS" derived from Falcon | Full text searched |

## Not yet standardised

| Source | Status | Relevant content |
|---|---|---|
| Fouque et al., **Falcon specification v1.2**, 2020. https://falcon-sign.info/falcon.pdf | Round-3 submission; the basis of every "Falcon" result here | 897/1,793-byte keys, 666/1,280-byte padded signatures; 27,933 verifications/s for Falcon-512 on a 2.3 GHz i5-8259U |
| **FIPS 206 (FN-DSA)** | No draft was available from NIST on the access date | None can be cited; FN-DSA numbers here are for a pre-draft interpretation |
| **EIP-8051** (ML-DSA) and **EIP-8052** (Falcon) | Ethereum *proposals*, status Draft | 666-byte padded Falcon signatures; ML-DSA keys must be carried because they cannot be recovered from a signature |

## Implementations

| Source | Type | Relevant content |
|---|---|---|
| Pornin, **New Efficient, Constant-Time Implementations of Falcon**, ePrint 2019/893 | Preprint | About 82,000 cycles per Falcon-512 verification on Skylake (abstract) |
| **fn-dsa** crate 0.4.0 and README (22 Jul 2026) | Experimental software | Says no FN-DSA draft is published and its choices are a best guess; 63,300 cycles per verification of one signature, 46,800 per additional one with a decoded key |
| **PQClean**: Kannwischer et al., 2022. doi:10.1109/EuroSPW55150.2022.00010 | Peer-reviewed | Origin of the Falcon C and AVX2 code used here and by liboqs |
| **Open Quantum Safe**: Stebila, Mosca, SAC 2016. doi:10.1007/978-3-319-69453-5_2; liboqs algorithm pages | Peer-reviewed; documentation | Falcon sourced from PQClean; ML-DSA x86-64 optimised code listed for Linux and Darwin only |
| Bernstein et al., **High-speed high-security signatures**, 2012. doi:10.1007/s13389-012-0027-1 | Peer-reviewed | Ed25519 design and batch verification |
| Bernstein et al., **The SPHINCS+ signature framework**, CCS 2019. doi:10.1145/3319535.3363229 | Peer-reviewed | Origin of SLH-DSA |

## Blockchain and protocol studies

| Source | Type | Finding used |
|---|---|---|
| Schemitt et al., TrustCom 2025, doi:10.1109/Trustcom66490.2025.00276 | Peer-reviewed | Measures PQ signatures with liboqs on several machines; reports Falcon-512 verification of 0.029 ms on an Apple M1 and category-5 ML-DSA verification faster than category-5 ECDSA on ARM |
| Sikeridis et al., NDSS 2020, doi:10.14722/ndss.2020.24203 | Peer-reviewed | PQ authentication cost in TLS 1.3 |
| Fernández-Caramés, Fraga-Lamas, IEEE Access 2020, doi:10.1109/ACCESS.2020.2968985 | Peer-reviewed review | Survey of PQ options for blockchains |
| Dinh et al., BLOCKBENCH, SIGMOD 2017, doi:10.1145/3035918.3064033 | Peer-reviewed | Shows that system throughput depends on layers this study does not measure |
| Holcomb et al., PQFabric, arXiv:2010.06571 | Preprint | Hybrid PQ signatures in Hyperledger Fabric |
| Mallick et al., arXiv:2512.13333 | Preprint (SoK) | Analytical result that signature size lowers throughput under fixed block limits |
| Jain, arXiv:2601.17785 | Preprint | Prototype blockchain with Falcon and ML-DSA |
| Sie, arXiv:2611.08108 | Preprint | On Ethereum, calldata pricing and not verification sets the cost of PQ signatures |

## Measurement method

Georges et al., OOPSLA 2007, doi:10.1145/1297027.1297033 (intervals over independent process runs); Kalibera and Jones, ISMM 2013, doi:10.1145/2464157.2464160 (where to place repetitions); Mytkowicz et al., ASPLOS 2009, doi:10.1145/1508244.1508275 (measurement bias from innocuous set-up); Microsoft, *Quality of Service*, Win32 documentation (QoS levels influence core selection and frequency).

Test vectors: NIST ACVP-Server (commit c719d09), C2SP Wycheproof (commit cb2308f), Falcon round-3 package. SHA-256 of every file is in `tests/vectors/PROVENANCE.json`.
