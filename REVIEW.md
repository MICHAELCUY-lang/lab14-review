# Engineering review for the head of IT

## Consolidated game-day table
| Drill | Expected | Measured failures | Measured recovery / data loss |
| --- | --- | --- | --- |
| web-a | 0 failed requests; surviving zones keep serving | 0/13 | No sampled outage; max latency 1.023 s |
| web-b | 0 failed requests; surviving zones keep serving | 0/13 | No sampled outage; max latency 1.017 s |
| web-a (watch.sh repeat) | 0 failed requests; surviving zones keep serving | 0/18 | No sampled outage; max latency 1.044 s |
| DB failover 1 | RTO <= 10 s; RPO 0 at light load | 19/29 | RTO 10.168 s; 0 ACKed rows lost |
| DB failover 2 | RTO <= 10 s; RPO 0 at light load | 29/39 | RTO 15.261 s; 0 ACKed rows lost |
| DELETE / restore | Data RTO <= 60 s; snapshot age <= 120 s plus dump time | 0/23 HTTP failures | Data RTO 9.167 s; 3 rows lost |

# Architecture and failure boundaries

```mermaid
flowchart TD
 U[Local users] --> L[HAProxy]
 L --> A[web-a]
 L --> B[web-b]
 L --> C[web-c]
 A --> P[PostgreSQL primary]
 B --> P
 C --> P
 W[Writer every 2 s] --> P
 P -->|async WAL| R[Replica]
 P -->|pg_dump every 120 s| K[Five local backups]
 F[failover.sh on host] -->|fence, promote, repoint| R
```

The diagram shows the normal operating layout before cleanup. A separate writer inserts one row every two seconds. Backup traffic reads the primary directly. The failover controller runs on the host and is started explicitly for each drill.

| Component | Copies | Failure effect | Decision |
| --- | --- | --- | --- |
| Load balancer | 1 HAProxy | All user access stops if it dies. | Accepted locally; AWS equivalent is a managed multi-AZ ALB. |
| Web tier | 3 services | One zone lost leaves 2; two lost leave 1. | Fixed for one-zone capacity rule, assuming 2 servers meet peak. |
| Database | Primary + async replica | Primary failure interrupts DB until promotion. | Automated local promotion; async data-loss risk remains. |
| DB address | 1 db_host file | Bad/stale address breaks all DB connections. | Accepted; overwrite in place and verify; AWS uses SSM/DNS. |
| Secrets | One host file per secret | Loss or permissions error blocks clients. | Ignored by Git; local storage still depends on host access control. |
| Backup | 1 service + 5 local dumps | Missed dumps or host loss can remove recovery path. | Accepted for lab; production needs monitored off-host copies. |
| Writer/controller | 1 each | Writes/automatic failover stop if controller dies. | Accepted; needs process supervision in production. |
| Laptop / Docker | 1 failure domain | Every container and volume can fail together. | Accepted local simulation limitation. |
| Region | 1 simulated region | No regional disaster recovery. | Accepted cost/scope limit; off-region recovery remains future work. |


# Task 2 | Static capacity and zone outage

| Layout | Instances before | After losing one zone | Meets peak of 2? |
| --- | --- | --- | --- |
| 2 AZs x 1 | 2 | 1 (50%) | No |
| 3 AZs x 1 | 3 | 2 (66.7%) | Yes |
| 2 AZs x 2 | 4 | 2 (50%) | Yes |

Three zones with one pre-running server each use three instances instead of four for the same single-zone-loss capacity rule. Static stability avoids depending on scarce capacity and new instance launches during an outage. An AWS ASG may still launch replacements to restore desired capacity or rebalance; immediate service must not depend on those launches. No ASG was deployed locally.

The extra third t3.micro costs $7.59/month using the exercise rate, or $8.39 including its 8 GB gp2 boot disk. Under the full public-IPv4 forecast it also adds a $3.65 web address and a $3.65 third-AZ ALB address: $15.69 total marginal monthly cost versus an otherwise comparable two-zone fleet. The Practice 14 price table was not supplied, so the handout bill rates were used explicitly.

| Action | Expected | Measured | Zones seen | Max latency |
| --- | --- | --- | --- | --- |
| web-a | 0 failed; 2 survivors after A / 1 after A+B | 0/13 failed | b, c | 1.023 s |
| web-b | 0 failed; 2 survivors after A / 1 after A+B | 0/13 failed | c | 1.017 s |
| web-a (watch.sh repeat) | 0 failed; 2 survivors after A / 1 after A+B | 0/18 failed | b, c | 1.044 s |

These are sequential light-load requests, not a CPU saturation benchmark. The survivor count proves the intended layout and routing, while the business assumption is that two instances carry peak. It does not establish a measured production throughput limit. Zero sampled failures does not exclude a shorter transient between samples.

The third row repeats the single-zone drill with the actual watch.sh wrapper running; its raw request output is retained as watch-sh-repeat.jsonl.

# Task 2 evidence | Zone outage

![Figure 4. Recorded zone kills and request measurements show B+C after A and C after A+B.](evidence/screenshots/zones.png)


# Task 3 | Automated database failover

| Run | Expected RTO / RPO | Measured RTO | Lost rows | User requests |
| --- | --- | --- | --- | --- |
| 1 | <=10 s; 0 rows at light load | 10.168 s | 0 / 8 ACKed | 19/29 failed |
| 2 | <=10 s; 0 rows at light load | 15.261 s | 0 / 7 ACKed | 29/39 failed |

Both runs exceeded the initial 10-second expectation. Readiness checks include a one-second sleep plus connection timeout and Docker overhead; the observed failed-check cadence was roughly 3.3 seconds. Promotion wait time also differed between runs. The 0.5-second HTTP probe and recorded request completion times limit precision; milliseconds are retained for traceability, not claimed as measurement accuracy.

RTO starts at the container engine FinishedAt time and ends at the first completed user response with db=ok. RPO is the set of writer-ACKed row IDs before that crash that do not exist on the promoted database. Sequence jumps after promotion are not counted as row loss. Every ACKed ID was present in both runs, but the sample is small and the replica is asynchronous.

## Automatic and manual work

After three failures, failover.sh stops the old primary, verifies that it is not running, promotes db-replica and overwrites db_host. It aborts if fencing cannot be confirmed. A human must then rebuild a standby from the promoted database and update the role mapping/controller before another real incident. The destructive down -v reset used between lab runs is only for disposable data.

## Explanation: durability, split brain and endpoint

Asynchronous streaming can lose committed WAL that has not reached the standby; loss depends on replication lag and cannot be bounded from these two successful runs. Synchronous Multi-AZ is designed to preserve committed data across the primary/standby failover case. It still does not protect against replicated operator mistakes.

Promoting on a network blip while the original primary can write creates split brain. Docker stop plus state verification provides lab fencing, but a production design needs a durable lease/quorum and fencing that the old node cannot evade. Host or control-plane loss remains outside this lab's protection.

RDS retains a stable endpoint name while DNS is redirected to the replacement primary. Applications must reconnect, respect DNS changes, retry transient failures with backoff and make retried writes idempotent. Local clients reread the host file for each connection. The local monitor is started explicitly and exits after its single promotion; it is not an always-on HA service.


# Task 4 | Restore after accidental DELETE

| Recovery item | Measured value |
| --- | --- |
| Backup / restore point | 2026-11-27T11:39:52+00:00; 20261127T113952Z.dump |
| DELETE time UTC | 2026-11-27T11:39:59.161+00:00 |
| Rows before DELETE | 302 |
| Replica rows after DELETE | 0 |
| Rows after restore | 299 |
| Rows lost (ID-set difference) | 3 |
| First user response with restored data | 2026-11-27T11:40:08.328+00:00 |
| Data RTO | 9.167 s / 0.153 min |
| pg_restore execution | 0.500 s |
| Completed dump files retained | 5 |
| Writer observation window | 620.0 s including restore; at least 10 minutes of writes before DELETE |

Expected: at most roughly 120 seconds plus dump runtime of writes lost, and data recovery within 60 seconds for this tiny dataset. pg_dump creates a consistent snapshot while writes continue. The filename records loop start, shortly before the snapshot. Only successful completed archives are published.

The newest pre-delete archive was restored into app_restored. Clients were stopped and database names swapped: app -> app_deleted, app_restored -> app. This preserves the fixed database name and retains the empty source for comparison. The maintenance window is included in RTO.

An HTTP 200 with zero rows after DELETE is not recovery. Data RTO ends only when a load-balanced response shows restored rows. Writer and backup were stopped before DELETE to freeze row counts and avoid overwriting the chosen recovery point; they resumed after validation.

Raw first_ok_s measures HTTP availability. Corrected data_rto_s excludes original-row responses during DELETE command issuance and requires an empty response followed by the restored snapshot count. It is reproducible from restore.jsonl.

## Explanation: why replication was insufficient

The standby replayed the valid DELETE, reaching zero rows too. Multi-AZ and replication preserve availability, including unwanted valid changes; recovery needs an earlier independent version. With local dumps, RPO depends on the age of the latest successful snapshot, dump time and missed backups. With PITR it depends on the selected restore timestamp and available WAL, not simply the backup retention period.

The actual pg_restore took 0.500 s; service stop/start, connection handling and validation dominated the remaining 8.667 s. Pre-provisioning the target and automating validation/connection switching would shorten the maintenance portion; a single run does not predict recovery time for a large database.

The AWS equivalent selects 14-day PITR retention. Moving from 7 to 14 or 30 days expands the recovery window and usually increases stored backup/WAL bytes; it does not improve RPO granularity. The forecast reserves $2.85 for 30 GB excess backups. Local five-dump retention covers only about 8-10 minutes and is accepted only for this demonstration.


# Task 5 | Explain and reduce the bill

The $212.97 bill is an exercise, not this machine's actual AWS bill. The forecast models the Compose region built on AWS in us-east-1 for 730 hours/month, using exercise unit prices for EC2, EBS, RDS, backups and logs. ALB and IPv4 inputs use the AWS pricing references listed later. This is the Local alternative's paper estimate; no AWS Pricing Calculator share link or AWS tag/schedule evidence is claimed.

| Line / service | Last $ | Next $ | Decision and reason |
| --- | --- | --- | --- |
| 1 EC2 web fleet | 7.59 | 22.77 | Replace: 3 x t3.micro; one per AZ |
| 2 Attached gp2 boot disks | 0.80 | 2.40 | Keep and scale: 3 x 8 GB |
| 3 Unattached old-db disk | 10.00 | 0.00 | Delete after ownership check; no retention requirement assumed |
| 4 Public IPv4 | 7.30 | 21.90 | Replace: 3 web IPs + minimum 3 ALB IPs; release idle EIP |
| 5 Unused NAT gateway | 33.75 | 0.00 | Delete: public web egress; private DB has no internet route |
| 6 Idle load-test RDS | 129.94 | 0.00 | Delete after confirming no dependency |
| 7 Shop RDS plus storage | 15.44 | 30.88 | Replace: Multi-AZ; exercise approximation doubles compute/storage |
| 8 Excess backup storage | 2.85 | 2.85 | Keep: 30 GB excess; restore-tested backups |
| 9 CloudWatch Logs | 5.30 | 1.06 | Resize: 2 GB ingest and 2 GB stored; explicit retention |
| 10 ALB + one average LCU | 0.00 | 22.27 | Add: replaces single HAProxy; traffic assumption, not a measured AWS bill |

Exact forecast before rounding is $104.125; the presented monthly total is $104.13. The difference between the rounded bill and forecast is $108.84. The three largest gross removals are the unused load-test RDS ($129.94), unused NAT gateway ($33.75) and unattached disk ($10.00), totaling $173.69 before added HA costs.

The forecast assumes 3 public web addresses plus a minimum of 3 public ALB addresses, no NAT, one average ALB LCU, doubled RDS compute/storage as a Multi-AZ exercise approximation, 30 GB excess backups, and 2 GB each of log ingestion/storage. It excludes taxes, variable transfer, T3 surplus CPU credits and growth. More ALB addresses, LCUs or data change the result; this is not a fixed-price quote.

Hidden costs include orphan EBS volumes, idle IPv4 addresses, NAT gateway hours/data, extra backup storage and log ingestion/retention. Boot volumes and ALB/LCU/public-IP costs must also be budgeted even when instance prices look small. Removing idle infrastructure reduces cost and attack surface; increasing replica and web capacity increases availability and spend.


# Architecture decisions and accepted risks

| Decision | Alternatives | Trade-off | Cost |
| --- | --- | --- | --- |
| ADR 1: 3 zones x 1 web | Alternative: 2 zones x 2. | Both retain 2 servers after one zone loss. Three instances reduce compute and disks; three AZs add placement complexity. | 3 x $7.59 compute; $8.39 less compute+disk than 4 web instances. |
| ADR 2: async local replica | Alternative: synchronous local standby or managed RDS Multi-AZ. | Async keeps local writes simple but cannot guarantee zero RPO. Production equivalent uses managed synchronous failover. | $30.88 RDS line under exercise doubling assumption, versus $15.44 single-AZ. |
| ADR 3: periodic dumps | Alternative: continuous WAL archiving/PITR. | Dumps are easy to inspect and restore but have a coarse snapshot RPO and only five local points. Production selects 14-day PITR. | $2.85 excess backup allowance; off-host local copies would add storage. |
| ADR 4: no unused NAT | Alternative: private web subnets with NAT or VPC endpoints. | Public web IPs allow outbound access; only ALB should reach app ports. Private database still has no internet route. | Removes $33.75 NAT; public IPs remain charged. |
| ADR 5: schedule dev only | Alternative: always-on dev or scheduling production. | Dev accepts off-hours downtime; production keeps static spare capacity. | $15.91 possible monthly compute saving; excluded from always-on forecast. |

Accepted risks: one Docker host, one HAProxy, one host config/secret copy, a manually started single-use failover controller, five same-host backup archives, no off-region DR, and no stress-test evidence for peak throughput. They make the lab inexpensive and reproducible but limit the availability claims. A monitored production design should replace those shared failure domains.

## If the budget is capped at $40/month

Give up always-on three-zone spare capacity, Multi-AZ and the ALB before removing basic security or backups. An explicitly non-HA demonstration could use one web instance ($7.59), one boot disk ($0.80), one web IPv4 ($3.65), single-AZ shop RDS ($15.44), backup excess ($2.85) and reduced logs ($1.06): about $31.39/month before excluded variable costs. This gives up zone tolerance and managed web load balancing; it cannot satisfy the two-survivor peak rule. Keep credential rotation, least privilege, a nonpublic database and tested recovery.


## Audit output before
```text
FAIL  db-primary publishes no port (got: 1)
FAIL  no PASSWORD= in container environment (got: 1)
PASS  web-a runs as non-root
FAIL  web-b runs as non-root (got: 0)
PASS  web-c runs as non-root
FAIL  no secret files tracked by Git (got: 2)
FAIL  no secret files in any reachable Git history (got: 1)
exit=1
```

## Audit output after
```text
PASS  db-primary publishes no port
PASS  no PASSWORD= in container environment
PASS  web-a runs as non-root
PASS  web-b runs as non-root
PASS  web-c runs as non-root
PASS  no secret files tracked by Git
PASS  no secret files in any reachable Git history
exit=0
```
