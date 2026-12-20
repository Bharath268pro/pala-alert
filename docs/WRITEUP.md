# Pala Alert · पाला अलर्ट · ਕੋਰਾ ਅਲਰਟ

**Village-level frost warnings for North Indian farmers, in their own language, with a check that someone actually acted.**

WeMakeDevs × AWS Winter Hacks 2026 · Theme: *Build for winter, run it on AWS*

- **Live app:** https://main.d2e0jhr4fjhi8e.amplifyapp.com/
- **Frost across India:** https://main.d2e0jhr4fjhi8e.amplifyapp.com/india.html
- **Repo:** https://github.com/Bharath268pro/pala-alert
- **Demo video:** `<your video URL>`

---

## The problem

Ground frost (*pala* in Hindi, *kora* in Punjabi) is one of winter's quietest crop killers in North India. On clear, windless nights from December to February, leaves and soil cool well below the air temperature a forecast reports. Potato, mustard, peas and nursery vegetables in Punjab, Haryana, UP and the hill states can be badly damaged overnight.

The protection is cheap and well known: **a light irrigation in the evening** (wet soil holds heat), or covering young plants. But it only works if the farmer decides *before dark*.

India already has strong building blocks: IMD and GKMS agro-advisories, the Meghdoot app, PMFBY and RWBCIS crop insurance, MIDH support for protected cultivation, and SDRF relief. What's missing at the last mile:

| Gap | Why it matters |
|---|---|
| Advisories are district-level | Frost depends on the exact village and the night's cloud and wind |
| Text, often in English or formal Hindi | Many farmers prefer to *hear* a short message in their own language |
| No confirmation | Nobody knows whether the warning reached the farmer in time |
| Little evidence afterwards | Insurance and relief claims need a record of the night |
| No national picture for planners | Where and when does frost actually hit, state by state? |

## What Pala Alert does

1. **Check any village in India.** Search a village name (Amazon Location Service). The app pulls tonight's hourly forecast for that ~5 km cell and a **fixed, transparent rules engine** decides LOW, MODERATE or HIGH risk, with an *irrigate-by* time. No AI model decides the risk.
2. **Alerts in the farmer's language.** Hindi, Punjabi or English text, read aloud by Amazon Polly.
3. **Follow-through.** Volunteers (for example Krishi Vigyan Kendra staff) register farmers. Every day at 5 PM IST a scheduled check starts one **Step Functions workflow per at-risk farmer**: send the alert (SNS), *wait* for the farmer to confirm "I will irrigate", and escalate to the village volunteer if no one does.
4. **Ask by voice.** A farmer can ask a follow-up question by voice. Amazon Transcribe handles Hindi and Punjabi, and Bedrock Nova Micro answers behind a Guardrail. Every number in the answer is checked against the forecast, and the app falls back to a fixed message if a number doesn't match.
5. **What to do and where to get help.** On risky nights a panel lists tonight's actions, the Kisan Call Centre number, and official links for IMD, PMFBY/RWBCIS, MIDH and SDRF. It quotes no unverified figures.
6. **Frost record.** A printable page with the night's hourly data, the thresholds used, the data source and the alert timeline, useful when talking to an agriculture or insurance office. It is clearly marked as not an official claim document.
7. **Farm sensor + auto-irrigation (AWS IoT Core).** Every 15 minutes a cloud virtual sensor publishes live current conditions for each registered farm to IoT Core, the same topic a field device would use. A reading that shows frost *raises* the risk (it can never lower it). With auto-irrigation on, a HIGH alert sets the pump's device shadow to ON until 08:00, and the virtual pump reports it back.
8. **Frost across India.** Four winters (2022–23 to 2025–26, plus the current one) of real archive weather for 66 points in all 36 states and union territories, run through the same rules. Charts show frost nights per state, a state's trend and the month distribution. Volunteers can subscribe to **state bulletins** for nights when their state is at risk.
9. **Warning lead time.** For every live alert the app records how many hours of warning the farmer had before the first frost-prone hour, and shows it on the alert board, the record and CloudWatch.

## How the risk is decided

| Rule | Threshold |
|---|---|
| Night window | 18:00 → 08:00 IST |
| Frost-prone hour | air ≤ 4 °C **and** cloud ≤ 30 % **and** wind ≤ 7 km/h |
| HIGH | lowest air ≤ 2 °C and ≥ 3 frost-prone hours |
| MODERATE | lowest air ≤ 4 °C with any frost-prone hour, or lowest air ≤ 2 °C |
| Irrigate by | 3 h before the first frost-prone hour, kept between 17:00 and 21:00 |
| No advice | forecast older than 6 h, or fewer than 10 usable hours |

Keeping this in code means the same night always gives the same answer, can be tested (64 offline tests) and can be explained to a farmer.

## Architecture on AWS

```
EventBridge Scheduler (17:00 IST daily) ─► Lambda evaluate ─► DynamoDB farmers ─► Open-Meteo forecast (cached per ~5 km cell)
   └─► Step Functions, one run per at-risk farmer:
         Prepare (sensor check, Polly audio → S3, pump shadow) ─► Notify (SNS, waitForTaskToken) ─► Confirmed | Escalate to volunteer
   └─► State bulletins ─► SNS StateBulletins (filter policy per state)

Browser ─► Amplify Hosting (public site, volunteer page, india.html, record.html)
        └─► AWS WAF ─► API Gateway ─┬─ public routes ─► Lambda api (Location search, risk, Polly, Transcribe, Bedrock + Guardrail, ack, records, state stats)
                                    └─ /admin/* (Cognito "volunteers") ─► Lambda admin (farmers, devices, alerts, bulletins, run check)

AWS IoT Core: pala/farms/<id>/telemetry ─► IoT rule ─► Lambda sensor_ingest ─► DynamoDB · device shadows for pumps
EventBridge Scheduler (daily) ─► Lambda climatology ─► Open-Meteo archive (ERA5) ─► S3 stats ─► charts
DynamoDB Streams ─► Lambda ─► CloudWatch custom metrics · Dashboard + alarms ─► SNS ops · AWS Budgets · X-Ray
```

**20 AWS services:**

| Area | Services |
|---|---|
| Hosting and API | Amplify Hosting, API Gateway, AWS WAF |
| Compute and orchestration | Lambda (Python 3.12, arm64), Step Functions, EventBridge Scheduler |
| Data | DynamoDB (single table, GSI, Streams, TTL), S3 |
| Maps and identity | Amazon Location Service (place search, map tiles), Amazon Cognito |
| IoT | AWS IoT Core (topic rule, things, device shadows) |
| Speech and AI | Amazon Polly, Amazon Transcribe, Amazon Bedrock (Nova Micro + Guardrails) |
| Messaging | Amazon SNS (filter policies per farmer and per state) |
| Operations | CloudWatch (logs, EMF metrics, dashboard, alarms), X-Ray, AWS Budgets, IAM, CloudFormation via AWS CDK |

Everything is defined in **AWS CDK (TypeScript)**, deployed in us-east-1, and fully serverless. It costs almost nothing when idle, and a $25 monthly budget alarm guards spending.

## Design choices

- **Code decides, AI explains.** The alert itself never passes through a model. Generative AI appears only in follow-up questions, where it is grounded in the night's facts, guarded and number-checked, with a fixed fallback.
- **Live by default, honest labels everywhere.** Every view uses tonight's live forecast unless you choose REPLAY (real archive weather for a past night). Sensor readings are marked SENSOR (a device) or VIRTUAL (cloud virtual sensor fed by live current conditions). Registered farmers are real volunteers and are never listed publicly.
- **Workflow over fire-and-forget.** Step Functions' `waitForTaskToken` makes "did the farmer act?" a first-class state, with escalation built in.
- **Least privilege and abuse protection.** WAF managed rules plus rate limiting, Cognito-group authorization on admin routes, a referer-restricted map key, and SNS filter policies so each farmer gets only their own alerts.
- **Accessible by default.** Large text, audio for every alert, three languages, no login needed for farmers, and a printable record.

## Results (verified live)

- Replaying **16 December 2024**: Hoshiarpur HIGH (0.4 °C), Jalandhar and Kapurthala MODERATE. Alerts were sent, confirmed and escalated through Step Functions, and CloudWatch counted each one.
- **All-India statistics** for 36 states and union territories across four winters. In 2024–25, Ladakh, J&K and Arunachal were at risk most nights, Himachal had 77 risky nights, West Bengal (Darjeeling hills) 29 and Punjab 3. The southern plains had almost none.
- **State bulletins** published for the at-risk states on a replayed night, filtered per state.
- A **sensor reading** stored through the IoT ingest path. A HIGH replay with auto-irrigation set the pump shadow to ON until 08:00.
- **WAF** blocked a sustained burst from one IP (403s) during testing.

## Limits we state openly

- The thresholds are a heuristic and have not been validated against field crop-damage data.
- ERA5 archive data is coarse and runs warm on clear nights, so the history likely *under*-counts frost, especially at hill stations.
- Only team volunteers are enrolled so far, not farmers in the field.
- Polly has no Punjabi voice, so Punjabi alerts are written in Gurmukhi and spoken in Hindi. The translations need review by native speakers.
- SMS needs DLT registration in India, so alerts currently go by email with a link and audio.
- No physical sensor is deployed yet. The VIRTUAL sensor uses Open-Meteo's live modelled current conditions (ground-surface temperature stands in for leaf temperature), so it is a second live signal, not a field measurement. A real device would publish to the same IoT topic over MQTT with X.509 certificates.

## What's next

- **Phone-call alerts are built but switched off.** Amazon Connect calls the farmer, Polly's neural voice reads the alert, and pressing 1 confirms it in the same Step Functions workflow. The code, the Connect infrastructure and its tests are in the repo (`infra/lib/calls.ts`, `backend/pala/calls.py`, `backend/handlers/call_response.py`). Our AWS account is provided by AISPL (India), and AWS doesn't allow Amazon Connect instances on AISPL accounts, so it can't run here. On a standard AWS account it turns on with `-c calls=true`. Indian numbers also need AWS to allow-list India (+91) for outbound calls.
- WhatsApp messages through a registered provider, so alerts reach farmers without email.
- Calibrating the thresholds with KVK field observations and IMD station data.
- Native-speaker review of the Hindi and Punjabi text, and more languages (Haryanvi, Bhojpuri, Pahari).
- Pilot with one KVK for a winter, measuring lead time and confirmation rates.

## AI tools used

| Tool | Used for |
|---|---|
| **Claude Code** (Anthropic; Claude Opus and Haiku models) | Idea analysis and planning; writing the backend (Python), infrastructure (AWS CDK TypeScript), web front end and tests; debugging deployments; drafting the README, this writeup and the demo script. All output was reviewed, run and tested before it was kept. |
| **Amazon Bedrock: Nova Micro + Guardrails** (inside the product) | Answers farmers' follow-up questions, grounded in the night's forecast facts and number-checked |
| **Amazon Transcribe** (inside the product) | Speech to text for Hindi, Punjabi and English voice questions |
| **Amazon Polly** (inside the product) | Speaks alerts aloud (Kajal neural voice) |
| **Amazon Polly** (demo video) | The demo video's narration is AI-voiced by Amazon Polly (generative voice Arjun, Indian English). The video was recorded from the live app and live AWS APIs with Playwright (`demo/`). |

Weather data comes from Open-Meteo (forecast and ERA5 archive). Map tiles and place search come from Amazon Location Service.
