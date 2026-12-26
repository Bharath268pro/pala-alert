# Pala Alert · पाला अलर्ट · ਕੋਰਾ ਅਲਰਟ

**Frost warnings for potato and mustard farmers in North India.** Built for WeMakeDevs × AWS Winter Hacks 2026.

**Docs:** [Writeup](docs/WRITEUP.md) · [Demo video script](docs/DEMO_SCRIPT.md) · [How to use every feature](docs/HOW_TO_USE.md)

On a clear, calm December night in Punjab or UP, ground frost can wipe out a potato or mustard crop. A light irrigation in the evening protects it, but only if the farmer knows in time. Volunteers (for example Krishi Vigyan Kendra staff) register farmers by searching for their village. At 5 PM IST every day Pala Alert checks tonight's forecast for each farmer's own village, decides the risk with fixed rules, and sends at-risk farmers a Hindi or Punjabi alert with a spoken message: *"Frost tonight, irrigate before 9 PM."* If the farmer doesn't confirm, a village volunteer is told. Anyone can also check their own village on the public site.

## Architecture

```
EventBridge Scheduler (17:00 Asia/Kolkata)   or   volunteer dashboard "Run check"
  └─► Lambda evaluate ─► registered farmers (DynamoDB) ─► Open-Meteo forecast per ~5 km cell
        │                └─► frost rules engine (pure Python, no model) ─► DynamoDB cache
        └─► Step Functions "pala-alert-farmer-alert", one run per at-risk farmer:
              Prepare alert ──► Send + wait for farmer (task token, timeout) ──► Farmer confirmed
                 │ text: fixed template (hi / pa / en)      │ SNS email, filter policy = this farmer only
                 │ audio: Polly Kajal (neural, hi-IN) → S3  └─ timeout ─► Tell village volunteer (SNS)

Browser ─┬─► Amplify Hosting: public site (Amazon Location map tiles via MapLibre) + volunteer.html
         └─► AWS WAF ─► API Gateway
                ├─ public ─► Lambda api
                │     ├─ GET  /places         village search (Amazon Location Service, geo-places)
                │     ├─ GET  /point          frost risk for any village in India
                │     ├─ GET  /night          LIVE tonight or REPLAY of a past night, demo districts
                │     ├─ POST /speak          Polly audio of the alert
                │     ├─ POST /ask            Bedrock Nova Micro + Guardrail, numbers checked, else fixed text
                │     ├─ POST /voice ...      S3 upload → Transcribe (hi-IN / pa-IN / en-IN) → /ask
                │     └─ POST /alerts/{id}/ack  SendTaskSuccess → workflow ends
                └─ /admin/* (Cognito authorizer, "volunteers" group) ─► Lambda admin
                      farmers CRUD (+ SNS subscribe with filter policy), alerts by night (GSI), run check

DynamoDB Streams (alert status changes) ─► Lambda stream_metrics ─► CloudWatch metrics (EMF)
CloudWatch dashboard "PalaAlert" + alarms ─► SNS ops email · AWS Budgets monthly alert

All-India frost data:
  EventBridge Scheduler (daily 06:00 IST) ─► Lambda climatology ─► Open-Meteo archive, 66 points in all 36 states/UTs
        └─► frost rules per night, 2022-23 → now ─► S3 stats/state-frost.json ─► GET /states/history ─► india.html charts
  5 PM evening check ─► tonight per state ─► SNS "StateBulletins" (filter policy: state) ─► subscribed volunteers

Farm sensors (AWS IoT Core):
  virtual sensor (Lambda, every 15 min, live Open-Meteo current conditions) or a real device
    ─► pala/farms/<farmer>/telemetry ─► IoT rule ─► Lambda sensor_ingest ─► DynamoDB SENSOR#<farmer>
  prepare alert: fresh sensor reading can raise risk to HIGH ─► HIGH + auto-irrigation ─► device shadow desired.pump=ON
```

**AWS services (20):** Amplify Hosting, API Gateway, AWS WAF, Lambda (Python 3.12, arm64), Step Functions, EventBridge Scheduler, DynamoDB (+ GSI, Streams, TTL), S3, Amazon Location Service (place search + map tiles), Amazon Cognito, AWS IoT Core (rules + device shadows), Polly, Transcribe, Bedrock (Nova Micro + Guardrails), SNS (with filter policies), CloudWatch (logs, custom metrics, dashboard, alarms), X-Ray, AWS Budgets, IAM, CloudFormation/CDK. Everything is defined in CDK (`infra/`).

## Built from India's frost-protection gaps

| Government measure | What Pala Alert adds |
|---|---|
| IMD / GKMS district advisories | A warning for the farmer's own village (about 5 km), in their language, with a spoken message and a confirmation step |
| Ground-frost forecasts | State bulletins for every state and UT, plus 4 winters of frost history per state (`india.html`) |
| PMFBY / RWBCIS weather-index insurance | A printable **frost record**: hourly data, thresholds, source and alert timeline. It is not an official claim document |
| MIDH protected cultivation | The help panel points to low tunnels, net houses and drip, with links to official sites and no unverified figures |
| WINDS hyperlocal stations | Optional **farm sensor** (AWS IoT Core) that can raise the risk when it measures frost, plus **auto-irrigation** through a device shadow |
| "Do advisories arrive early enough?" | **Lead time** per alert: hours between sending or confirming and the first frost-prone hour, on the alert board, the record and CloudWatch |

## How the risk is decided (code, not a model)

| Rule | Threshold |
|---|---|
| Night window | 18:00 → 08:00 IST |
| Frost-prone hour | 2 m air ≤ 4 °C **and** cloud ≤ 30 % **and** wind ≤ 7 km/h |
| HIGH | lowest air ≤ 2 °C and at least 3 frost-prone hours |
| MODERATE | lowest air ≤ 4 °C with any frost-prone hour, or lowest air ≤ 2 °C |
| Irrigate by | 3 h before the first frost-prone hour, kept between 17:00 and 21:00 |
| No advice | forecast older than 6 h, or fewer than 10 usable hours |

Why: on clear, calm nights the ground and leaves cool several degrees below the 2 m air temperature a forecast reports, so frost forms while the forecast still says +2 to +4 °C.

## Where the model is allowed

Only in follow-up questions. Bedrock Nova Micro gets the night's facts as JSON and must answer from them, behind a Guardrail that blocks pesticide-dose and money advice. Every number in its reply is checked: a number next to "degrees" must match a temperature fact, and any other number must appear in the facts. Otherwise the app returns the fixed rules message. The fallback is also used if Bedrock is unavailable. Alert text itself never goes through a model.

## Replay mode

`scripts/find_frost_nights.py` scans the Open-Meteo archive (ERA5) with the same rules and writes `web/frost-nights.json`. Over winters 2024–25 and 2025–26 it found 11 risky nights. The headline one is **16 December 2024, Hoshiarpur: HIGH, 0.4 °C**, with Jalandhar and Kapurthala MODERATE.

## Run the tests

```powershell
cd backend
python -m pip install pytest boto3
python -m pytest -q
```

103 tests cover the rules, message templates, Q&A grounding, API routing, village search parsing, farmer validation, the volunteer group check, per-point caching, metrics format, stream status detection, state coverage, climatology counts, state bulletins, sensor validation and adjustment, lead time, frost records, bulletin and device admin routes, live forecasts after midnight, the virtual sensor and pump, keeping farmers private, shared email subscriptions, and phone-call alerts (number checks, call script, call outcomes). They run offline.

## Deploy

Prerequisites: Node 20+, Python 3.12+, AWS CDK CLI, and a bootstrapped account (`cdk bootstrap`).

```powershell
cd infra
npm install
npx cdk deploy --profile bharathG -c alertEmail=you@example.com -c ackTimeoutMinutes=3 --outputs-file ..\cdk-outputs.json
cd ..
.\scripts\deploy_web.ps1         # uploads web/ to Amplify with API URL, map key and Cognito settings
```

Create a volunteer login (Cognito emails a temporary password):

```powershell
aws cognito-idp admin-create-user --profile bharathG --region us-east-1 --user-pool-id <UserPoolId> --username you@example.com --user-attributes Name=email,Value=you@example.com Name=email_verified,Value=true
aws cognito-idp admin-add-user-to-group --profile bharathG --region us-east-1 --user-pool-id <UserPoolId> --username you@example.com --group-name volunteers
```

The website is on Amplify Hosting rather than CloudFront, because new AWS accounts must be verified by AWS Support before they can create CloudFront distributions.

- `alertEmail` subscribes an address to the farmer, volunteer and ops SNS topics, and receives the AWS Budgets alert. Confirm each email AWS sends you.
- `budgetUsd`: monthly budget for the alert (default 25).
- `ackTimeoutMinutes`: how long to wait for the farmer before escalating. The default is 120; use 3 for a demo.
- `-c guardrail=false` skips the Bedrock Guardrail if your account can't create one.
- **Bedrock model access:** enable Amazon Nova Micro in the Bedrock console (Model access) in us-east-1. Until then the Q&A uses the fixed rules message.

The stack prints `AppUrl` (Amplify), `UserPoolId`, `DashboardUrl` and `EvaluateFunction`.

## Demo script (3 minutes)

1. Open `AppUrl`. Search **"Mahilpur"** in *Check my village* (Amazon Location) to get tonight's risk for that exact village on the Amazon Location map.
2. Switch to **Replay**, choose **2024-12-16**. Hoshiarpur turns red: 0.4 °C, irrigate by 9 PM. Press **Listen** (Polly), then switch the language to ਪੰਜਾਬੀ and हिंदी.
3. Ask "सिंचाई कब करूँ?" by voice (Transcribe), and show the answer label: Bedrock, or the fixed message.
4. Open **Volunteer sign-in** (Cognito). Add a farmer by searching for their village, then press **Replay this real night** for 2024-12-16.
5. Show the Step Functions run in the console waiting for the farmer. Open an alert from the board and press **I will irrigate**: the board shows ACKED and the run ends at "Farmer confirmed". Another alert times out and shows ESCALATED ("Volunteer notified").
6. Open **Frost across India** (`india.html`): tonight's risk for every state and UT on the map, then the 4-winter charts (frost nights per state, one state's trend, Dec/Jan/Feb).
7. On a HIGH card, open the **help panel** and the **frost record** (Print / Save as PDF).
8. Volunteer page: **Add sensor** for a farmer at a cold place and turn auto-irrigation on. Within 15 minutes a VIRTUAL reading (live current conditions) arrives through AWS IoT Core. When that farmer's alert is HIGH, the board shows "💧 pump" and the virtual pump reports ON in the device shadow.
9. Open the CloudWatch dashboard (`DashboardUrl`): alerts sent, confirmed and escalated, lead time, sensors and pumps, bulletins, Bedrock vs fallback answers, API and WAF traffic, and alarms.

## Save AWS credits: turn it off and on

```powershell
.\scripts\aws_power.ps1 status   # what is on, and the last days' spend before credits
.\scripts\aws_power.ps1 off      # pause: removes AWS WAF and the CloudWatch dashboard, disables the 3 schedules
.\scripts\aws_power.ps1 on       # everything back, exactly as before
.\scripts\aws_power.ps1 delete   # remove the whole stack (asks you to type DELETE; data and links are lost)
```

Paused, the website, API, data and sign-in keep working, so the app can still be opened and tried; only the
evening check, daily statistics, virtual sensor, WAF protection and dashboard are off. Fully on, idle cost was about
$0.36 a day, mostly WAF (a web ACL is billed every hour it exists) and the dashboard. `off`/`on` redeploy the stack
with `-c paused=true/false`, because deleting CloudFormation-managed resources by hand would break the next deploy.

Rebuild the all-India statistics on demand:

```powershell
aws lambda invoke --profile bharathG --region us-east-1 --function-name <ClimatologyFunction> --invocation-type Event out.json
```

## What this does not claim

- The frost thresholds are a heuristic. They are not validated against field observations or crop-damage data.
- Forecasts are for a village rounded to a ~5 km cell (district centre for the demo cards), not an individual field.
- ERA5 reanalysis runs warmer than station readings on clear nights, so replay likely under-counts frost nights.
- Everything runs on live data by default. REPLAY (real archive weather) is only used when you pick a past night. Farmers are added by volunteers (the old SIMULATED demo farmers were removed), and registered farmers are never listed on the public site.
- Polly has no Punjabi voice, so Punjabi alerts are shown in Gurmukhi and spoken in Hindi.
- Hindi and Punjabi wording should be checked by native speakers.
- SMS isn't used: commercial SMS in India requires DLT registration. Alerts go by SNS email with a link, and the farmer page plays the audio.
- **Phone calls are built but off.** `infra/lib/calls.ts` (Amazon Connect instance, US caller ID, call flow) and `backend/pala/calls.py` / `handlers/call_response.py` call the farmer, speak the alert with Polly Kajal, and let them press 1 to confirm. That confirmation goes through the same `alerts.confirm()` as the web link. They deploy only with `-c calls=true`: **AISPL (India) AWS accounts can't create Amazon Connect instances**, and calling +91 numbers also needs an AWS Support country allow-list request. While calls are off, the volunteer page hides the phone field and the backend doesn't store phone numbers.
- Farmers don't sign in: an alert is confirmed by whoever holds its unguessable link. Volunteer actions require Cognito sign-in in the `volunteers` group. The public API sits behind AWS WAF (managed rules + 300 requests per 5 minutes per IP) and API Gateway throttling.
- Guardrails are tuned for English, so their coverage of Hindi and Punjabi questions is limited. The number check still applies in every language.
- All-India statistics use 1–3 points per state, and ERA5's coarse grid smooths hill stations, so Ooty and Munnar rarely show frost even though it happens there. Treat the counts as comparisons between states and winters, not official totals.
- No physical sensor is deployed. The VIRTUAL sensor (`handlers/virtual_sensor.py`) publishes Open-Meteo's live modelled current conditions, with ground-surface temperature standing in for leaf temperature. It's a second live signal, not a field measurement. `scripts/sim_farm_sensor.py` is a test device. A real device would use MQTT over TLS with an X.509 certificate and an IoT policy. Sensors can only raise the risk, never lower it.
- Auto-irrigation only sets a desired pump state. Whether and how a real pump switches is up to the device and the farmer.
- Government schemes are described in general terms with links. Coverage, eligibility and amounts vary by state, crop and year.
- Lead time is measured only for LIVE alerts. Replays show a "planned" lead time from the 17:00 schedule.

## Project layout

```
backend/pala/      rules engine, Open-Meteo client, templates, Q&A, speech, storage, places, farmers, alerts, metrics
backend/handlers/  Lambda entry points: api, admin, evaluate, alert_steps, stream_metrics, climatology, sensor_ingest, virtual_sensor
backend/tests/     offline tests
web/               public site + volunteer.html (no build step); config.js is rewritten at deploy
infra/             CDK app (TypeScript): pala-stack, auth (Cognito), monitoring (CloudWatch), security (WAF, Budgets)
scripts/           archive scan for replay nights, test sensor device, removal of old demo farmers, web deploy
```

AI coding tool used: Claude Code.
