# Pala Alert: demo video script (2:55)

Target length is under 3 minutes. Each scene lists what to show on screen and what to say. The narration runs at about 150 words per minute, so stick to the words given or trim them.

## Before you record

- [ ] Signed in at `volunteer.html` in one tab (Cognito). Sign in once beforehand so the hosted UI doesn't slow down the take.
- [ ] Tabs open, in this order:
  1. `https://main.d2e0jhr4fjhi8e.amplifyapp.com/` (public site)
  2. `…/india.html`
  3. `…/volunteer.html`
  4. AWS console → Step Functions → `pala-alert-farmer-alert`
  5. AWS console → CloudWatch → Dashboards → `PalaAlert`
  6. Your email inbox (for the alert email)
- [ ] **Real farmers, live data.** On `volunteer.html` → Add farmer, register yourself (and a teammate) with your own email. Put one at a village that `india.html` shows as HIGH or MODERATE *tonight* (often Srinagar, Tawang, Leh or a Himachal hill village), and one in Punjab. Click the SNS confirmation email for each.
- [ ] On the cold-place farmer: **Add sensor** and turn **Auto-irrigation ON**. Within 15 minutes the VIRTUAL sensor reading appears in the row.
- [ ] About 5 minutes before recording, press **Check tonight for all farmers** (LIVE). Confirm one alert from its email and leave one unconfirmed, so the board shows ACKED and, after 3 minutes, ESCALATED, and the dashboard has datapoints.
- [ ] Record in the evening or night (after about 17:00 IST), when tonight's forecast is the live story. If no farmer location is at risk tonight, say so honestly and use the replay shot in Scene 3.
- [ ] Browser zoom 110–125 %, notifications off, and the console region set to **N. Virginia (us-east-1)**.
- [ ] Optional: Bedrock Nova Micro enabled (Bedrock console → Model access). If it isn't, show the "fixed rules message" label and say so. Don't hide it.

## Scene 1 · The problem (0:00–0:18)

**Screen:** public site, map of Punjab. Let it sit for a moment, then slowly zoom.

**Say:**
> "On a clear, still December night in Punjab, frost can kill a potato or mustard crop in a few hours. The fix is cheap: a light irrigation in the evening. But only if the farmer knows *before* dark. District advisories exist, but they're too coarse, in the wrong language, and nobody checks if they arrived. This is Pala Alert, built entirely on AWS."

## Scene 2 · Check any village (0:18–0:40)

**Screen:** *Check my village* → type **Mahilpur** → Find → pick the result. The map flies there and the risk card appears.

**Say:**
> "Anyone can type their village. Amazon Location Service finds it, and the map uses Amazon Location tiles with India's official borders. A Lambda pulls tonight's hourly forecast for that 5-kilometre cell, and plain code decides the risk: frost-prone hours, the lowest temperature, and an irrigate-by time. No AI guesses the risk."

## Scene 3 · Tonight's alert, in the farmer's language (0:40–1:05)

**Screen:** search tonight's cold village (the one your farmer is registered at). The card is HIGH or MODERATE (LIVE). Press **▶ Listen**. Switch to **ਪੰਜਾਬੀ**, then **हिंदी**. Scroll to the help panel on the card.
*(If nothing in India is at risk tonight: **Replay a real night** → 2024-12-16, Hoshiarpur HIGH 0.4 °C, and say "tonight is calm, so here is a real past frost night".)*

**Say:**
> "This is tonight's live forecast for a cold village: frost risk, and the time to irrigate by. Amazon Polly reads the alert aloud in Hindi. The text switches to Punjabi or English. On risky nights a help panel shows what to do tonight, the Kisan Call Centre number, and official links for crop insurance, MIDH and state relief."

## Scene 4 · Ask by voice (1:05–1:20)

**Screen:** press **🎤 Speak**, say *"सिंचाई कब करूँ?"*, stop. Show the transcript and the answer with its label.

**Say:**
> "Farmers can ask by voice. Amazon Transcribe understands Hindi and Punjabi. Bedrock Nova Micro answers behind a Guardrail, and every number in its answer is checked against the forecast. If a number doesn't match, the app falls back to the fixed rules message."

## Scene 5 · Alerts that make sure someone acts (1:20–1:55)

**Screen:** volunteer tab (already signed in with Cognito) → Alerts board for tonight (LIVE). Cut to Step Functions: one execution *waiting*, one finished at **Farmer confirmed**, one at **Tell village volunteer**. Cut to the inbox: the alert email. Open the alert link → **I will irrigate** → back to the board, which shows **ACKED**.

**Say:**
> "Volunteers sign in with Cognito and register farmers by village. Every evening at 5 PM, EventBridge Scheduler runs the check. Each at-risk farmer gets a Step Functions workflow. SNS emails their alert, with audio, and the workflow *waits* for them. The farmer taps 'I will irrigate' and the workflow ends. If nobody confirms, the village volunteer is told. Nobody slips through."

## Scene 6 · Farm sensor and auto-irrigation (1:55–2:15)

**Screen:** Farmers table → the cold-place farmer's row: **VIRTUAL** reading (air and ground °C, a few minutes old), **Auto-irrigation ON**, and **💧 pump ON (virtual pump)**. Then the IoT Core console → **MQTT test client**, subscribed to `pala/farms/#`, showing a live reading, and Things → `farm-<id>` → Device shadow with `desired` and `reported` `pump: ON`.

**Say:**
> "Every farm can have a sensor on AWS IoT Core. Until real hardware is in the field, a virtual sensor publishes live ground and air conditions every 15 minutes, labelled VIRTUAL. If it shows frost, the risk goes up. It can never go down. With auto-irrigation on, a HIGH alert sets the pump's device shadow to ON until morning."

## Scene 7 · Frost across India (2:15–2:35)

**Screen:** `india.html`. The tonight map with coloured markers, then the state bar chart; switch the winter; pick **Himachal Pradesh** in the trend chart; scroll to the coldest-nights table.

**Say:**
> "Zoom out to all 36 states and union territories. A daily Lambda replays four winters of real archive weather through the same rules and stores the results in S3. You can see where and when frost hits, and volunteers can subscribe to state bulletins that SNS sends whenever a state is at risk tonight."

## Scene 8 · Running it on AWS (2:35–2:55)

**Screen:** CloudWatch dashboard `PalaAlert`: alerts sent, confirmed and escalated, lead time, sensors and pumps, bulletins, API and WAF traffic, alarms. End on the public site with the URL visible.

**Say:**
> "Twenty AWS services, all in CDK, serverless, behind WAF, with a budget alarm. CloudWatch tracks every alert, and how many hours of warning farmers actually got. Pala Alert: frost warnings that reach the farmer in time. Built for winter, running on AWS."

## Shot list (if you edit instead of recording in one take)

| # | Clip | Length |
|---|---|---|
| 1 | Map of Punjab, slow zoom | 18 s |
| 2 | Village search → Mahilpur card | 22 s |
| 3 | Replay 16 Dec 2024, Listen, language switch, help panel | 25 s |
| 4 | Voice question and answer | 15 s |
| 5 | Volunteer board, Step Functions graph, email, I will irrigate, ACKED | 35 s |
| 6 | Sensor row, pump badge, IoT shadow | 20 s |
| 7 | india.html map and charts | 20 s |
| 8 | CloudWatch dashboard, end card | 20 s |

## Tips

- Say the AWS service name *while* its effect is on screen. Judges are checking for "show AWS in use".
- Hide the access-key profile, account ID and any email address before recording, or blur them in editing.
- If the voice question is slow, cut the wait in editing rather than speeding up the narration.
- Don't show a fake LIVE alert. If tonight is LOW everywhere, say "tonight is calm, so here's a replay of a real frost night", which is honest and still makes the point.
