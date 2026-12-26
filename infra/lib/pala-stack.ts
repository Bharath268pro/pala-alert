import * as path from "path";
import * as cdk from "aws-cdk-lib";
import * as amplify from "aws-cdk-lib/aws-amplify";
import * as apigw from "aws-cdk-lib/aws-apigateway";
import * as bedrock from "aws-cdk-lib/aws-bedrock";
import * as dynamodb from "aws-cdk-lib/aws-dynamodb";
import * as iam from "aws-cdk-lib/aws-iam";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as eventsources from "aws-cdk-lib/aws-lambda-event-sources";
import * as location from "aws-cdk-lib/aws-location";
import * as logs from "aws-cdk-lib/aws-logs";
import * as s3 from "aws-cdk-lib/aws-s3";
import * as scheduler from "aws-cdk-lib/aws-scheduler";
import * as sns from "aws-cdk-lib/aws-sns";
import * as subs from "aws-cdk-lib/aws-sns-subscriptions";
import * as sfn from "aws-cdk-lib/aws-stepfunctions";
import * as tasks from "aws-cdk-lib/aws-stepfunctions-tasks";
import { PhoneCalls } from "./calls";
import { Construct } from "constructs";
import { VolunteerAuth } from "./auth";
import { FarmIot } from "./iot";
import { Monitoring } from "./monitoring";
import { SecurityGuards, WEB_ACL_NAME } from "./security";

const ROOT = path.join(__dirname, "..", "..");
const MODEL_ID = "amazon.nova-micro-v1:0";
const WORKFLOW_NAME = "pala-alert-farmer-alert";
const MAPS_KEY_NAME = "pala-alert-maps";

export class PalaAlertStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props?: cdk.StackProps) {
    super(scope, id, props);

    // Context: -c alertEmail=you@example.com -c ackTimeoutMinutes=3 -c guardrail=false -c budgetUsd=25
    const alertEmail: string | undefined = this.node.tryGetContext("alertEmail");
    // Phone calls need Amazon Connect, which AISPL (India) accounts can't create: off unless -c calls=true.
    const withCalls = String(this.node.tryGetContext("calls") ?? "false") === "true";
    // -c paused=true: keep the site, API and data, but remove what bills while idle (WAF, dashboard)
    // and switch off the schedules. Deploy without it to turn everything back on. See scripts/aws_power.ps1.
    const paused = String(this.node.tryGetContext("paused") ?? "false") === "true";
    const scheduleState = paused ? "DISABLED" : "ENABLED";
    const ackTimeoutMinutes = Number(this.node.tryGetContext("ackTimeoutMinutes") ?? 120);
    const withGuardrail = String(this.node.tryGetContext("guardrail") ?? "true") !== "false";
    const budgetUsd = Number(this.node.tryGetContext("budgetUsd") ?? 25);

    // ---------- web app (Amplify Hosting, manual deploys via scripts/deploy_web.ps1) ----------
    // CloudFront needs account verification on new accounts, so the static site is hosted on Amplify.
    const webApp = new amplify.CfnApp(this, "WebApp", {
      name: "pala-alert",
      platform: "WEB",
      customHeaders: [
        "customHeaders:",
        "  - pattern: '**'",
        "    headers:",
        "      - key: 'X-Content-Type-Options'",
        "        value: 'nosniff'",
        "      - key: 'Referrer-Policy'",
        "        value: 'strict-origin-when-cross-origin'",
        "      - key: 'Strict-Transport-Security'",
        "        value: 'max-age=31536000'",
      ].join("\n"),
    });
    const webBranch = new amplify.CfnBranch(this, "WebBranch", {
      appId: webApp.attrAppId,
      branchName: "main",
      stage: "PRODUCTION",
    });
    const appUrl = `https://${webBranch.branchName}.${webApp.attrDefaultDomain}`;

    // ---------- storage ----------
    const data = new dynamodb.Table(this, "Data", {
      partitionKey: { name: "pk", type: dynamodb.AttributeType.STRING },
      sortKey: { name: "sk", type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      timeToLiveAttribute: "expires_at",
      stream: dynamodb.StreamViewType.NEW_AND_OLD_IMAGES, // alert status changes -> metrics
      removalPolicy: cdk.RemovalPolicy.DESTROY, // hackathon sandbox
    });
    // Alerts by night, for the volunteer dashboard.
    data.addGlobalSecondaryIndex({
      indexName: "gsi1",
      partitionKey: { name: "gsi1pk", type: dynamodb.AttributeType.STRING },
      sortKey: { name: "gsi1sk", type: dynamodb.AttributeType.STRING },
    });

    const media = new s3.Bucket(this, "Media", {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
      lifecycleRules: [
        { prefix: "voice/", expiration: cdk.Duration.days(7) },
        { prefix: "transcripts/", expiration: cdk.Duration.days(7) },
        { prefix: "audio/", expiration: cdk.Duration.days(30) },
      ],
      // The browser uploads voice questions with a short-lived presigned URL, only from the web app.
      cors: [{ allowedMethods: [s3.HttpMethods.PUT], allowedOrigins: [appUrl], allowedHeaders: ["Content-Type"], maxAge: 3000 }],
    });

    // ---------- notifications ----------
    // Farmer emails subscribe with a filter policy on farmer_id (see backend/pala/farmers.py).
    const farmerTopic = new sns.Topic(this, "FarmerAlerts", { displayName: "Pala Alert" });
    const volunteerTopic = new sns.Topic(this, "VolunteerAlerts", { displayName: "Pala Alert volunteer" });
    // One bulletin per HIGH/MODERATE state; subscriptions filter on the `state` attribute.
    const bulletinTopic = new sns.Topic(this, "StateBulletins", { displayName: "Pala Alert state bulletin" });
    if (alertEmail) {
      farmerTopic.addSubscription(new subs.EmailSubscription(alertEmail));
      volunteerTopic.addSubscription(new subs.EmailSubscription(alertEmail));
    }

    // ---------- Bedrock guardrail (Q&A only) ----------
    let guardrail: bedrock.CfnGuardrail | undefined;
    if (withGuardrail) {
      guardrail = new bedrock.CfnGuardrail(this, "QaGuardrail", {
        name: "pala-alert-qa",
        description: "Keeps farmer Q&A to the frost forecast.",
        blockedInputMessaging: "I can only help with the frost forecast. Please contact your Krishi Vigyan Kendra.",
        blockedOutputsMessaging: "I can only help with the frost forecast. Please contact your Krishi Vigyan Kendra.",
        topicPolicyConfig: {
          topicsConfig: [
            {
              name: "ChemicalDosage",
              type: "DENY",
              definition: "Advice on pesticide, fungicide, herbicide or fertiliser products, doses or mixing.",
              examples: ["How much fungicide should I spray on potatoes?", "Which pesticide stops frost damage?"],
            },
            {
              name: "MoneyAdvice",
              type: "DENY",
              definition: "Advice on loans, crop insurance claims, market prices or selling crops.",
              examples: ["Should I take a loan for my crop?", "What price will mustard sell at?"],
            },
          ],
        },
        contentPolicyConfig: {
          filtersConfig: [
            { type: "HATE", inputStrength: "HIGH", outputStrength: "HIGH" },
            { type: "INSULTS", inputStrength: "HIGH", outputStrength: "HIGH" },
            { type: "SEXUAL", inputStrength: "HIGH", outputStrength: "HIGH" },
            { type: "VIOLENCE", inputStrength: "HIGH", outputStrength: "HIGH" },
            { type: "MISCONDUCT", inputStrength: "HIGH", outputStrength: "HIGH" },
            { type: "PROMPT_ATTACK", inputStrength: "HIGH", outputStrength: "NONE" },
          ],
        },
      });
    }

    // ---------- Amazon Location: map tiles key for the browser ----------
    new location.CfnAPIKey(this, "MapsKey", {
      keyName: MAPS_KEY_NAME,
      description: "Pala Alert web map tiles",
      noExpiry: true,
      restrictions: {
        allowActions: ["geo-maps:GetTile", "geo-maps:GetStaticMap"],
        allowResources: [`arn:aws:geo-maps:${this.region}::provider/default`],
        allowReferers: [`${appUrl}/*`, "http://127.0.0.1:8765/*"],
      },
    });

    // ---------- Lambda functions ----------
    const code = lambda.Code.fromAsset(path.join(ROOT, "backend"), {
      exclude: ["tests", "tests/*", "**/__pycache__", ".pytest_cache"],
    });
    const commonEnv: Record<string, string> = {
      DATA_TABLE: data.tableName,
      MEDIA_BUCKET: media.bucketName,
      MODEL_ID,
      ALLOWED_ORIGIN: appUrl,
      ...(guardrail ? { GUARDRAIL_ID: guardrail.attrGuardrailId, GUARDRAIL_VERSION: "DRAFT" } : {}),
    };
    const fn = (id: string, handler: string, timeout: number, env: Record<string, string> = {}) =>
      new lambda.Function(this, id, {
        runtime: lambda.Runtime.PYTHON_3_12,
        architecture: lambda.Architecture.ARM_64,
        handler,
        code,
        memorySize: 512,
        timeout: cdk.Duration.seconds(timeout),
        environment: { ...commonEnv, ...env },
        tracing: lambda.Tracing.ACTIVE,
        logGroup: new logs.LogGroup(this, `${id}Logs`, {
          retention: logs.RetentionDays.ONE_MONTH,
          removalPolicy: cdk.RemovalPolicy.DESTROY,
        }),
      });

    const apiFn = fn("ApiFn", "handlers.api.handler", 29);
    const evaluateFn = fn("EvaluateFn", "handlers.evaluate.handler", 120, { STATE_BULLETIN_TOPIC_ARN: bulletinTopic.topicArn });
    const climatologyFn = fn("ClimatologyFn", "handlers.climatology.handler", 600);
    const sensorFn = fn("SensorIngestFn", "handlers.sensor_ingest.handler", 10);
    const virtualSensorFn = fn("VirtualSensorFn", "handlers.virtual_sensor.handler", 60);
    const callResponseFn = fn("CallResponseFn", "handlers.call_response.handler", 8);
    const prepareFn = fn("PrepareFn", "handlers.alert_steps.prepare", 30);
    const notifyFn = fn("NotifyFn", "handlers.alert_steps.notify", 15, { FARMER_TOPIC_ARN: farmerTopic.topicArn, APP_URL: appUrl });
    const escalateFn = fn("EscalateFn", "handlers.alert_steps.escalate", 15, { VOLUNTEER_TOPIC_ARN: volunteerTopic.topicArn });
    const adminFn = fn("AdminFn", "handlers.admin.handler", 29, {
      FARMER_TOPIC_ARN: farmerTopic.topicArn,
      EVALUATE_FUNCTION: evaluateFn.functionName,
      STATE_BULLETIN_TOPIC_ARN: bulletinTopic.topicArn,
    });
    const streamFn = fn("StreamMetricsFn", "handlers.stream_metrics.handler", 15);

    for (const f of [apiFn, evaluateFn, prepareFn, notifyFn, escalateFn, adminFn, sensorFn, callResponseFn]) data.grantReadWriteData(f);
    data.grantReadData(virtualSensorFn);
    media.grantReadWrite(climatologyFn); // stats/*.json
    bulletinTopic.grantPublish(evaluateFn);
    adminFn.addToRolePolicy(new iam.PolicyStatement({
      actions: ["sns:Subscribe", "sns:ListSubscriptionsByTopic"],
      resources: [bulletinTopic.topicArn],
    }));
    adminFn.addToRolePolicy(new iam.PolicyStatement({
      actions: ["sns:GetSubscriptionAttributes"],
      resources: [bulletinTopic.topicArn, `${bulletinTopic.topicArn}:*`],
    }));
    new FarmIot(this, "FarmIot", { ingestFn: sensorFn, shadowWriters: [prepareFn, virtualSensorFn], thingAdmins: [adminFn], publishers: [virtualSensorFn] });
    media.grantReadWrite(apiFn); // audio cache, voice uploads, transcripts (Transcribe uses the caller's access)
    media.grantReadWrite(prepareFn);
    farmerTopic.grantPublish(notifyFn);
    volunteerTopic.grantPublish(escalateFn);
    evaluateFn.grantInvoke(adminFn);
    adminFn.addToRolePolicy(new iam.PolicyStatement({
      actions: ["sns:Subscribe", "sns:Unsubscribe", "sns:ListSubscriptionsByTopic", "sns:GetSubscriptionAttributes", "sns:SetSubscriptionAttributes"],
      resources: [farmerTopic.topicArn],
    }));
    // Unsubscribe is authorized on the subscription ARN, which lives under the topic ARN.
    adminFn.addToRolePolicy(new iam.PolicyStatement({
      actions: ["sns:Unsubscribe", "sns:GetSubscriptionAttributes", "sns:SetSubscriptionAttributes"],
      resources: [`${farmerTopic.topicArn}:*`],
    }));

    const polly = new iam.PolicyStatement({ actions: ["polly:SynthesizeSpeech"], resources: ["*"] });
    apiFn.addToRolePolicy(polly);
    prepareFn.addToRolePolicy(polly);
    apiFn.addToRolePolicy(new iam.PolicyStatement({
      actions: ["transcribe:StartTranscriptionJob", "transcribe:GetTranscriptionJob"],
      resources: ["*"],
    }));
    apiFn.addToRolePolicy(new iam.PolicyStatement({
      actions: ["geo-places:SearchText"],
      resources: [`arn:aws:geo-places:${this.region}::provider/default`],
    }));
    apiFn.addToRolePolicy(new iam.PolicyStatement({
      actions: ["bedrock:InvokeModel"],
      resources: [`arn:aws:bedrock:${this.region}::foundation-model/${MODEL_ID}`],
    }));
    if (guardrail) {
      apiFn.addToRolePolicy(new iam.PolicyStatement({
        actions: ["bedrock:ApplyGuardrail"],
        resources: [guardrail.attrGuardrailArn],
      }));
    }

    // Alert status changes (DynamoDB Streams) -> CloudWatch metrics.
    streamFn.addEventSource(new eventsources.DynamoEventSource(data, {
      startingPosition: lambda.StartingPosition.LATEST,
      batchSize: 50,
      retryAttempts: 2,
      bisectBatchOnError: true,
      filters: [lambda.FilterCriteria.filter({ dynamodb: { Keys: { pk: { S: lambda.FilterRule.beginsWith("ALERT#") } } } })],
    }));

    // ---------- alert workflow (Step Functions) ----------
    const prepare = new tasks.LambdaInvoke(this, "Prepare alert (text + Polly audio)", {
      lambdaFunction: prepareFn,
      payloadResponseOnly: true,
    });
    const waitForAck = new tasks.LambdaInvoke(this, "Send alert and wait for farmer", {
      lambdaFunction: notifyFn,
      integrationPattern: sfn.IntegrationPattern.WAIT_FOR_TASK_TOKEN,
      payload: sfn.TaskInput.fromObject({
        alert_id: sfn.JsonPath.stringAt("$.alert_id"),
        taskToken: sfn.JsonPath.taskToken,
      }),
      taskTimeout: sfn.Timeout.duration(cdk.Duration.minutes(ackTimeoutMinutes)),
      resultPath: "$.ack",
    });
    const escalate = new tasks.LambdaInvoke(this, "No reply: tell village volunteer", {
      lambdaFunction: escalateFn,
      payloadResponseOnly: true,
      resultPath: "$.escalation",
    });
    waitForAck.addCatch(escalate.next(new sfn.Succeed(this, "Volunteer notified")), {
      errors: ["States.Timeout"],
      resultPath: "$.error",
    });

    const workflowLogs = new logs.LogGroup(this, "AlertWorkflowLogs", {
      retention: logs.RetentionDays.ONE_MONTH,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });
    const alertWorkflow = new sfn.StateMachine(this, "AlertWorkflow", {
      stateMachineName: WORKFLOW_NAME,
      definitionBody: sfn.DefinitionBody.fromChainable(
        prepare.next(waitForAck).next(new sfn.Succeed(this, "Farmer confirmed")),
      ),
      timeout: cdk.Duration.days(1),
      tracingEnabled: true,
      logs: { destination: workflowLogs, level: sfn.LogLevel.ERROR },
    });
    alertWorkflow.grantStartExecution(evaluateFn);
    // Granted by the workflow's fixed name, not its resource, to avoid a dependency loop.
    for (const f of [apiFn, callResponseFn]) {
      f.addToRolePolicy(new iam.PolicyStatement({
        actions: ["states:SendTaskSuccess", "states:SendTaskFailure", "states:SendTaskHeartbeat"],
        resources: [`arn:aws:states:${this.region}:${this.account}:stateMachine:${WORKFLOW_NAME}`],
      }));
    }
    // Phone-call alerts (Amazon Connect), only with -c calls=true.
    const phoneCalls = withCalls ? new PhoneCalls(this, "PhoneCalls", { responseFn: callResponseFn, callers: [notifyFn], collectors: [adminFn] }) : undefined;
    evaluateFn.addEnvironment("ALERT_STATE_MACHINE_ARN", alertWorkflow.stateMachineArn);

    // ---------- 17:00 IST every day ----------
    const schedulerRole = new iam.Role(this, "SchedulerRole", {
      assumedBy: new iam.ServicePrincipal("scheduler.amazonaws.com"),
    });
    evaluateFn.grantInvoke(schedulerRole);
    new scheduler.CfnSchedule(this, "EveningCheck", {
      name: "pala-alert-evening-check",
      description: "Check tonight's frost risk at 5 PM IST and alert farmers.",
      scheduleExpression: "cron(0 17 * * ? *)",
      scheduleExpressionTimezone: "Asia/Kolkata",
      flexibleTimeWindow: { mode: "OFF" },
      state: scheduleState,
      target: { arn: evaluateFn.functionArn, roleArn: schedulerRole.roleArn, input: "{}" },
    });
    // All-India frost statistics: refresh the winter in progress every day at 06:00 IST (finished winters are cached).
    climatologyFn.grantInvoke(schedulerRole);
    new scheduler.CfnSchedule(this, "DailyClimatology", {
      name: "pala-alert-daily-climatology",
      description: "Rebuild state frost statistics from the Open-Meteo archive.",
      scheduleExpression: "cron(0 6 * * ? *)",
      scheduleExpressionTimezone: "Asia/Kolkata",
      flexibleTimeWindow: { mode: "OFF" },
      state: scheduleState,
      target: { arn: climatologyFn.functionArn, roleArn: schedulerRole.roleArn, input: "{}" },
    });

    // Cloud virtual sensor: live Open-Meteo current conditions -> AWS IoT Core, every 15 minutes.
    virtualSensorFn.grantInvoke(schedulerRole);
    new scheduler.CfnSchedule(this, "VirtualSensor", {
      name: "pala-alert-virtual-sensor",
      description: "Publish VIRTUAL farm sensor readings (live current conditions) to AWS IoT Core.",
      scheduleExpression: "rate(15 minutes)",
      flexibleTimeWindow: { mode: "OFF" },
      state: scheduleState,
      target: { arn: virtualSensorFn.functionArn, roleArn: schedulerRole.roleArn, input: "{}" },
    });

    // ---------- volunteer sign-in (Cognito) ----------
    const auth = new VolunteerAuth(this, "Auth", { appUrl });

    // ---------- API ----------
    const api = new apigw.RestApi(this, "Api", {
      restApiName: "pala-alert",
      deployOptions: { stageName: "prod", throttlingRateLimit: 10, throttlingBurstLimit: 20, tracingEnabled: true },
      // The web app is on another origin (Amplify), so browsers need CORS preflight answers.
      defaultCorsPreflightOptions: {
        allowOrigins: [appUrl],
        allowMethods: ["GET", "POST", "DELETE", "OPTIONS"],
        allowHeaders: ["Content-Type", "Authorization"],
      },
    });
    const authorizer = new apigw.CognitoUserPoolsAuthorizer(this, "VolunteerAuthorizer", {
      cognitoUserPools: [auth.userPool],
      authorizerName: "pala-alert-volunteers",
    });
    // Public routes: everything except /admin goes to the API Lambda.
    const publicIntegration = new apigw.LambdaIntegration(apiFn);
    api.root.addMethod("ANY", publicIntegration);
    api.root.addProxy({ anyMethod: true, defaultIntegration: publicIntegration });
    // Volunteer routes: Cognito sign-in required.
    api.root.addResource("admin").addProxy({
      anyMethod: true,
      defaultIntegration: new apigw.LambdaIntegration(adminFn),
      defaultMethodOptions: { authorizer, authorizationType: apigw.AuthorizationType.COGNITO },
    });
    // Errors produced by API Gateway itself (401 from the authorizer, throttling) also need CORS headers.
    for (const [name, type] of [
      ["Unauthorized", apigw.ResponseType.UNAUTHORIZED],
      ["Default4xx", apigw.ResponseType.DEFAULT_4XX],
      ["Default5xx", apigw.ResponseType.DEFAULT_5XX],
    ] as const) {
      api.addGatewayResponse(name, { type, responseHeaders: { "Access-Control-Allow-Origin": `'${appUrl}'` } });
    }

    // ---------- security + cost guards ----------
    new SecurityGuards(this, "Security", { api, alertEmail, monthlyBudgetUsd: budgetUsd, withWaf: !paused });

    // ---------- monitoring ----------
    const monitoring = new Monitoring(this, "Monitoring", {
      api,
      functions: {
        api: apiFn, evaluate: evaluateFn, prepare: prepareFn, notify: notifyFn, escalate: escalateFn,
        admin: adminFn, streamMetrics: streamFn, climatology: climatologyFn, sensorIngest: sensorFn,
        virtualSensor: virtualSensorFn, callResponse: callResponseFn,
      },
      evaluateFn,
      workflow: alertWorkflow,
      webAclName: WEB_ACL_NAME,
      alertEmail,
      withDashboard: !paused,
    });

    // ---------- outputs ----------
    new cdk.CfnOutput(this, "AppUrl", { value: appUrl });
    if (phoneCalls) {
      new cdk.CfnOutput(this, "ConnectInstanceId", { value: phoneCalls.instance.attrId });
      new cdk.CfnOutput(this, "CallerIdNumber", { value: phoneCalls.phone.attrAddress });
      new cdk.CfnOutput(this, "CallResponseFunction", { value: callResponseFn.functionName });
    }
    new cdk.CfnOutput(this, "AmplifyAppId", { value: webApp.attrAppId });
    new cdk.CfnOutput(this, "ApiUrl", { value: api.url });
    new cdk.CfnOutput(this, "AlertWorkflowArn", { value: alertWorkflow.stateMachineArn });
    new cdk.CfnOutput(this, "EvaluateFunction", { value: evaluateFn.functionName });
    new cdk.CfnOutput(this, "DataTable", { value: data.tableName });
    new cdk.CfnOutput(this, "UserPoolId", { value: auth.userPool.userPoolId });
    new cdk.CfnOutput(this, "UserPoolClientId", { value: auth.client.userPoolClientId });
    new cdk.CfnOutput(this, "CognitoDomain", { value: auth.domain.baseUrl() });
    new cdk.CfnOutput(this, "MapsKeyName", { value: MAPS_KEY_NAME });
    new cdk.CfnOutput(this, "ClimatologyFunction", { value: climatologyFn.functionName });
    new cdk.CfnOutput(this, "Paused", { value: paused ? "true" : "false" });
    if (monitoring.dashboard) {
      new cdk.CfnOutput(this, "DashboardUrl", {
        value: `https://${this.region}.console.aws.amazon.com/cloudwatch/home?region=${this.region}#dashboards/dashboard/${monitoring.dashboard.dashboardName}`,
      });
    }
  }
}
