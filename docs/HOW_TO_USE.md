# How to use every feature of Pala Alert

A hands-on walkthrough of everything the app does, in the order you'd show it. Each step says what to do, what you should see, and which AWS service is doing the work.

**Live links**

| Page | URL |
|---|---|
| Public site | https://main.d2e0jhr4fjhi8e.amplifyapp.com/ |
| Frost across India | https://main.d2e0jhr4fjhi8e.amplifyapp.com/india.html |
| Volunteer dashboard | https://main.d2e0jhr4fjhi8e.amplifyapp.com/volunteer.html |
| CloudWatch dashboard | AWS console → CloudWatch → Dashboards → `PalaAlert` (us-east-1) |
| Workflow | AWS console → Step Functions → `pala-alert-farmer-alert` |

---

## 0. One-time setup (owner only)

Do these once. Several only you can do, because they involve your email or password.

1. **Confirm the SNS emails.** AWS sent "AWS Notification – Subscription Confirmation" emails for the FarmerAlerts, VolunteerAlerts, OpsAlerts and StateBulletins topics. Click **Confirm subscription** in each. Unconfirmed topics deliver nothing.
2. **Volunteer login.** Cognito emailed you a temporary password. The first time you sign in at `volunteer.html`, it asks you to set a new one.
3. **Enable Bedrock (optional but recommended).** AWS console → Amazon Bedrock → **Model access** (us-east-1) → enable **Amazon Nova Micro**. Until then, voice and text questions get the fixed rules message, which is labelled as such.
4. **Add real farmers** on `volunteer.html` (section 3.2): yourself and teammates, with your own emails. Put at least one at a village that `india.html` shows at risk tonight, so live alerts fire. (The old SIMULATED demo farmers were removed with `scripts\remove_sim_farmers.py`.)
5. **Security housekeeping.** Move the `*_credentials.csv` / `*_accessKeys.csv` files out of the project folders and never commit them.

In PowerShell, load the full PATH before any `aws`, `npx` or `python` command:

```powershell
$env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
```

---

## 1. Public site (no login), for farmers and anyone

### 1.1 Tonight's risk for the demo districts
- Open the public site. The **Tonight** tab is selected and the cards show LIVE risk for 9 North Indian districts.
- Click a card or a map marker to see **Why this risk level** (lowest temperature, frost-prone hours, cloud and wind).
- *AWS:* API Gateway → Lambda `api` → forecast cached in DynamoDB. The map tiles come from Amazon Location Service, with India's political view.

### 1.2 Check my village (any village in India)
- In **Check my village**, type a village name (for example *Mahilpur*) → **Find** → pick the right result.
- The map flies there and shows a card for that village: risk, lowest °C and irrigate-by time.
- *AWS:* Amazon Location Service place search (restricted to India) → Lambda risk check for that ~5 km cell.

### 1.3 Replay a real frost night
- Click **Replay a real night** and choose **2024-12-16**, or pick any date in the date box.
- Hoshiarpur shows **HIGH, 0.4 °C**; Jalandhar and Kapurthala show **MODERATE**. The label says **REPLAY** because this is real archive weather, not tonight.

### 1.4 Language and audio
- Switch **हिंदी / ਪੰਜਾਬੀ / English** at the top. Card text and alert wording change.
- Press **▶ Listen** on a card. Amazon Polly speaks the alert. Punjabi is spoken in Hindi, because Polly has no Punjabi voice.

### 1.5 Help & schemes panel
- On a **HIGH** or **MODERATE** card (use the 2024-12-16 replay), open the panel *"🛟 What to do tonight, and where to get help"*.
- It shows tonight's actions (light irrigation, covering nurseries), the **Kisan Call Centre number 1800-180-1551**, and official links for IMD/Meghdoot, PMFBY/RWBCIS, MIDH and SDRF.
- It doesn't appear on LOW cards. That's by design.

### 1.6 Frost record (printable)
- On a card, click **📄 Frost record**.
- You get the hourly table for 18:00 → 08:00, the rules used, the frost-prone hours, the data source and fetch time, and the "not an official document" notice.
- Click **🖨 Print / Save as PDF**.

### 1.7 Ask a question (text or voice)
- **Text:** type *"When should I irrigate?"* or *"सिंचाई कब करूँ?"* → **Ask**.
- **Voice:** press **🎤 Speak**, allow the microphone, ask in Hindi, Punjabi or English, then press again to stop. The transcript appears, then the answer.
- The answer is labelled either **Bedrock** (grounded, Guardrail, every number checked) or the **fixed rules message** (the fallback).
- *AWS:* S3 upload → Amazon Transcribe → Bedrock Nova Micro + Guardrail.

### 1.8 Farmer alert page
- Farmers reach this from the link in their alert email: `…/#alert=<id>`.
- It shows the alert in their language, an audio player, the help panel, a frost-record link, and **I will irrigate**.
- Pressing **I will irrigate** confirms the alert. The Step Functions run ends at *Farmer confirmed*, and the volunteer board shows **ACKED**.
- If a pump was requested, the page says *"💧 Your farm pump was asked to switch on until …"*.

---

## 2. Frost across India (`india.html`)

- **Tonight map and table:** every one of the 36 states and union territories, coloured by tonight's worst risk (LIVE), with the place and lowest °C.
- **Frost-risk nights by state:** a stacked HIGH/MODERATE bar chart. Use the winter selector to switch between 2022–23, 2023–24, 2024–25, 2025–26 and the current winter so far.
- **One state over four winters:** pick a state (try Himachal Pradesh or Punjab) to see its trend.
- **When frost happens:** risky nights by month (Dec, Jan, Feb).
- **Coldest nights per state:** the date, place and lowest °C for the selected winter.
- **About this data:** explains the sources and limits. Read it before you quote any numbers.
- *AWS:* a daily EventBridge schedule (06:00 IST) → Lambda `climatology` → S3 `stats/state-frost.json` → API.

To rebuild the statistics now instead of waiting for 06:00:

```powershell
aws lambda invoke --profile bharathG --region us-east-1 --function-name PalaAlert-ClimatologyFn76ED8AFB-mSqoDTDjcFp7 --invocation-type Event out.json
```

---

## 3. Volunteer dashboard (`volunteer.html`, Cognito sign-in)

### 3.1 Sign in
- Click **Sign in**. You're sent to the Cognito hosted page. Log in with your email and password, and you return to the dashboard.
- Only users in the Cognito group **volunteers** can use the admin features. Anyone else gets "not a volunteer".

### 3.2 Add a farmer
- **Farmers → Add farmer:** enter the name, search the village (**Search**, Amazon Location), pick it, choose a language, and optionally an email for alerts.
- When you add an email, SNS sends that address a confirmation link. The farmer must click it before they receive alerts. Each farmer only gets their own alerts (SNS filter policy).
- To remove a farmer, use the delete button on their row.

### 3.3 Run a check
- **Check tonight for all farmers** runs the same job as the 5 PM schedule, right now (LIVE).
- **Replay this real night:** choose a past risky night (for example 2024-12-16) to run the full alert workflow on real archive weather. Best for demos.
- Within about a minute, alerts appear on the board and emails go out.

### 3.4 Alerts board
- Pick the **Night** and click **Refresh**.
- Each row shows the farmer, level, irrigate-by time, status (**SENT → ACKED** or **ESCALATED**), lead time (planned for replays, measured for LIVE alerts), a 📄 record link and a **💧 pump** badge if a pump was requested.
- Escalation happens when no one confirms within the timeout (3 minutes in this demo deployment; 2 hours by default).
- *AWS:* the DynamoDB GSI (alerts by night); Step Functions shows each run.

### 3.5 Farm sensor and auto-irrigation
- In the Farmers table, click **Add sensor** on a farmer. This creates the IoT thing `farm-<farmerId>`.
- Click **Auto-irrigation OFF · turn on** to switch it on.
- The row shows the latest sensor reading and its age, plus the pump state from the device shadow.
- **Live readings arrive by themselves.** Every 15 minutes the cloud **virtual sensor** (Lambda `VirtualSensorFn`, EventBridge Scheduler) reads Open-Meteo's live current conditions for the farm: air temperature, humidity, wind, and modelled ground-surface temperature. It publishes them to AWS IoT Core on `pala/farms/<farmerId>/telemetry`, the same topic a real device uses. The row shows **VIRTUAL** with the reading's age.
- To see readings arrive: AWS IoT Core → **MQTT test client** → subscribe to `pala/farms/#`. To trigger one now instead of waiting:

  ```powershell
  aws lambda invoke --profile bharathG --region us-east-1 --function-name <VirtualSensorFunction> out.json
  ```

- A real device can publish to the same topic. `scripts\sim_farm_sensor.py <farmerId> --frost` is a test device; it needs a network that doesn't block `*.iot.amazonaws.com`.
- When tonight's check makes that farmer's alert HIGH (from the forecast, or because the virtual sensor shows frost now), the board shows **💧 pump** and the device shadow gets `desired.pump = ON` until 08:00. On its next run the virtual pump reports `ON`, and `OFF` again after 08:00.
- Rules: a fresh reading (under 60 minutes old) can only **raise** the risk to HIGH. It never lowers it.
- To check the shadow in the console: AWS IoT Core → **All devices → Things** → `farm-<farmerId>` → **Device Shadows** → Classic Shadow.

### 3.6 State frost bulletins
- In **State frost bulletins**, pick a state, enter an email, and click **Subscribe**. Confirm the email SNS sends.
- After each evening check (or a replay run for all farmers), every state at HIGH or MODERATE gets one bulletin, sent only to that state's subscribers.
- The list below the form shows the bulletins sent for recent nights.

---

## 4. Behind the scenes in the AWS console

| What to open | What to look for |
|---|---|
| **Step Functions** → `pala-alert-farmer-alert` → Executions | Graph view: Prepare → Notify (waiting) → *Farmer confirmed* or *Tell village volunteer* |
| **CloudWatch** → Dashboards → `PalaAlert` | Alerts sent, confirmed and escalated; warning lead time; sensors, pumps and bulletins; Bedrock vs fallback answers; API traffic and errors; WAF allowed vs blocked; alarms |
| **CloudWatch** → Alarms | 3 alarms (`pala-alert-api-5xx`, `pala-alert-lambda-errors`, `pala-alert-evening-check-failed`) → OpsAlerts email |
| **EventBridge** → Scheduler → Schedules | `pala-alert-evening-check` 17:00 IST daily, `pala-alert-daily-climatology` 06:00 IST daily, `pala-alert-virtual-sensor` every 15 minutes |
| **DynamoDB** → Tables → `PalaAlert-Data…` → Explore items | `FARMER`, `ALERT#…`, `SENSOR#…`, `BULLETIN#…`, cached cells |
| **S3** → media bucket | `audio/` (Polly), `voice/` + `transcripts/` (Transcribe), `stats/` (India data) |
| **IoT Core** → Message routing → Rules | `pala_farm_telemetry` → Lambda; **MQTT test client** subscribed to `pala/farms/#` shows live readings |
| **Amazon Location** → Maps / API keys | `pala-alert-maps` (referer-restricted) |
| **Cognito** → User pools → `us-east-1_FN0I8tZuZ` | Users and the `volunteers` group |
| **WAF** → Web ACLs (us-east-1, regional) | Rate rule of 300 requests per 5 minutes per IP, plus managed rule groups |
| **Billing** → Budgets | $25 monthly budget with an email alert |
| **X-Ray** → Traces | Request traces across API Gateway → Lambda → AWS calls |

---

## 5. Full end-to-end run (about 10 minutes)

1. Public site → **Replay** 2024-12-16 → check the HIGH card, **Listen**, switch language, open the help panel and the frost record.
2. Ask one voice question.
3. `india.html` → look at tonight's map, then switch winters in the charts.
4. Volunteer page → sign in → make sure your cold-place farmer has a sensor with auto-irrigation ON and a recent VIRTUAL reading.
5. **Replay this real night** 2024-12-16.
6. Open your email → click the alert link → **I will irrigate**. Leave a second alert unconfirmed.
7. Wait 3 minutes → **Refresh** the board: one **ACKED**, one **ESCALATED**, and a pump badge on the cold-place farmer if its alert is HIGH.
8. Step Functions: open both executions.
9. CloudWatch dashboard: the counts went up (allow 1–2 minutes for metrics to appear).

## 6. Phone-call alerts (optional, off on this account)

The call code is in the repo but not deployed. Amazon Connect can't be created on AISPL (India) AWS accounts. On a standard AWS account:

```powershell
npx cdk deploy --profile <profile> -c alertEmail=you@example.com -c calls=true --outputs-file ..\cdk-outputs.json
```

Then rerun `scripts\deploy_web.ps1`. The volunteer page shows a **Mobile for calls** field and a **Phone call** column. To call Indian numbers, open an AWS Support case: Service "Connect (Number Management)", category "Country Allowlisting for Outbound Calls", country India (+91, IN). To test without a phone, use Amazon Connect **Testing and Simulation** on the "Pala frost alert call" flow, with DTMF 1.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| No alert email | You haven't confirmed the SNS subscription, or the farmer has no email. Check spam. |
| Answer always says "fixed rules message" | Nova Micro isn't enabled in Bedrock Model access. |
| Map is blank at first | Tiles are slow to load. Wait or reload. The key only works from the Amplify domain. |
| Volunteer page says not authorised | Your user isn't in the `volunteers` Cognito group. |
| Simulator: "could not resolve … iot.amazonaws.com" | Your network's DNS blocks AWS IoT. Use another network, such as a phone hotspot. |
| 403 from the API after many refreshes | The WAF rate limit (300 requests per 5 minutes per IP) blocked you. Wait 5 minutes. |
| Tonight shows all LOW | It's a calm night. Use **Replay** for a real frost night. |
