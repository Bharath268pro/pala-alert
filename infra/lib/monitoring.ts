import * as cdk from "aws-cdk-lib";
import * as apigw from "aws-cdk-lib/aws-apigateway";
import * as cloudwatch from "aws-cdk-lib/aws-cloudwatch";
import * as actions from "aws-cdk-lib/aws-cloudwatch-actions";
import * as lambda from "aws-cdk-lib/aws-lambda";
import * as sns from "aws-cdk-lib/aws-sns";
import * as subs from "aws-cdk-lib/aws-sns-subscriptions";
import * as sfn from "aws-cdk-lib/aws-stepfunctions";
import { Construct } from "constructs";

interface MonitoringProps {
  api: apigw.RestApi;
  functions: Record<string, lambda.IFunction>;
  evaluateFn: lambda.IFunction;
  workflow: sfn.StateMachine;
  webAclName: string;
  alertEmail?: string;
  withDashboard?: boolean;
}

/** CloudWatch dashboard, custom metrics (EMF from the Lambdas) and alarms that email the operator. */
export class Monitoring extends Construct {
  readonly dashboard?: cloudwatch.Dashboard;
  readonly opsTopic: sns.Topic;

  constructor(scope: Construct, id: string, props: MonitoringProps) {
    super(scope, id);
    const region = cdk.Stack.of(this).region;

    this.opsTopic = new sns.Topic(this, "OpsAlerts", { displayName: "Pala Alert ops" });
    if (props.alertEmail) this.opsTopic.addSubscription(new subs.EmailSubscription(props.alertEmail));
    const notify = new actions.SnsAction(this.opsTopic);

    const custom = (name: string, label: string) =>
      new cloudwatch.Metric({ namespace: "PalaAlert", metricName: name, statistic: "Sum", period: cdk.Duration.hours(1), label });

    // ---------- alarms ----------
    const api5xx = new cloudwatch.Alarm(this, "Api5xx", {
      alarmName: "pala-alert-api-5xx",
      alarmDescription: "The public API returned 5 or more server errors in 5 minutes.",
      metric: props.api.metricServerError({ period: cdk.Duration.minutes(5), statistic: "Sum" }),
      threshold: 5,
      evaluationPeriods: 1,
      comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
      treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
    });
    // A math-expression alarm may sum at most 10 metrics, so functions are alarmed in groups of 10.
    const fnEntries = Object.entries(props.functions);
    const lambdaAlarms: cloudwatch.Alarm[] = [];
    for (let g = 0; g * 10 < fnEntries.length; g++) {
      const errorMetrics: Record<string, cloudwatch.IMetric> = {};
      fnEntries.slice(g * 10, g * 10 + 10).forEach(([name, fn], i) => {
        errorMetrics[`e${i}`] = fn.metricErrors({ period: cdk.Duration.minutes(5), statistic: "Sum", label: name });
      });
      lambdaAlarms.push(new cloudwatch.Alarm(this, g === 0 ? "LambdaErrors" : `LambdaErrors${g + 1}`, {
        alarmName: g === 0 ? "pala-alert-lambda-errors" : `pala-alert-lambda-errors-${g + 1}`,
        alarmDescription: "A Pala Alert Lambda function failed in the last 5 minutes.",
        metric: new cloudwatch.MathExpression({
          expression: Object.keys(errorMetrics).join("+"),
          usingMetrics: errorMetrics,
          period: cdk.Duration.minutes(5),
          label: "Lambda errors",
        }),
        threshold: 1,
        evaluationPeriods: 1,
        comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
        treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
      }));
    }
    const eveningCheck = new cloudwatch.Alarm(this, "EveningCheckFailed", {
      alarmName: "pala-alert-evening-check-failed",
      alarmDescription: "The 5 PM frost check failed, so farmers may not be alerted tonight.",
      metric: props.evaluateFn.metricErrors({ period: cdk.Duration.minutes(5), statistic: "Sum" }),
      threshold: 1,
      evaluationPeriods: 1,
      comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
      treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
    });
    for (const alarm of [api5xx, ...lambdaAlarms, eveningCheck]) alarm.addAlarmAction(notify);

    // ---------- dashboard ----------
    const fiveMin = { period: cdk.Duration.minutes(5), statistic: "Sum" };
    // The dashboard costs about $3 a month, so a paused stack (-c paused=true) leaves it out.
    if (props.withDashboard !== false) {
    this.dashboard = new cloudwatch.Dashboard(this, "Dashboard", {
      dashboardName: "PalaAlert",
      defaultInterval: cdk.Duration.days(1),
      widgets: [
        [
          new cloudwatch.TextWidget({
            markdown: "# Pala Alert\nFrost alerts for farmers. Custom metrics come from the Lambdas (EMF) and from DynamoDB Streams on alert status changes.",
            width: 24, height: 2,
          }),
        ],
        [
          new cloudwatch.SingleValueWidget({
            title: "Alerts (last 24 h)", width: 12, height: 5, setPeriodToTimeRange: true,
            metrics: [custom("AlertsSent", "Sent"), custom("AlertsAcked", "Confirmed by farmer"), custom("AlertsEscalated", "Escalated to volunteer")],
          }),
          new cloudwatch.SingleValueWidget({
            title: "Evening checks (last 24 h)", width: 12, height: 5, setPeriodToTimeRange: true,
            metrics: [custom("FarmersChecked", "Farmers checked"), custom("FarmersAtRisk", "Farmers at risk"), custom("ForecastFailures", "Forecast failures")],
          }),
        ],
        [
          new cloudwatch.GraphWidget({
            title: "Alert outcomes", width: 12, height: 6, stacked: true,
            left: [custom("AlertsAcked", "Confirmed"), custom("AlertsEscalated", "Escalated")],
          }),
          new cloudwatch.GraphWidget({
            title: "Farmer questions: Bedrock vs fixed rules message", width: 12, height: 6, stacked: true,
            left: [custom("AnswersBedrock", "Bedrock Nova Micro"), custom("AnswersFallback", "Rules fallback")],
          }),
        ],
        [
          new cloudwatch.GraphWidget({
            title: "API requests and errors", width: 12, height: 6,
            left: [props.api.metricCount(fiveMin), props.api.metricClientError(fiveMin), props.api.metricServerError(fiveMin)],
          }),
          new cloudwatch.GraphWidget({
            title: "API latency (p90, ms)", width: 12, height: 6,
            left: [props.api.metricLatency({ period: cdk.Duration.minutes(5), statistic: "p90" })],
          }),
        ],
        [
          new cloudwatch.GraphWidget({
            title: "Alert workflow runs (Step Functions)", width: 12, height: 6,
            left: [props.workflow.metricStarted(fiveMin), props.workflow.metricSucceeded(fiveMin), props.workflow.metricFailed(fiveMin)],
          }),
          new cloudwatch.GraphWidget({
            title: "WAF requests", width: 12, height: 6,
            left: ["AllowedRequests", "BlockedRequests"].map((name) => new cloudwatch.Metric({
              namespace: "AWS/WAFV2", metricName: name, statistic: "Sum", period: cdk.Duration.minutes(5),
              dimensionsMap: { WebACL: props.webAclName, Region: region, Rule: "ALL" },
            })),
          }),
        ],
        [
          new cloudwatch.GraphWidget({
            title: "Lambda errors", width: 12, height: 6, stacked: true,
            left: Object.entries(props.functions).map(([name, fn]) => fn.metricErrors({ ...fiveMin, label: name })),
          }),
          new cloudwatch.GraphWidget({
            title: "Lambda duration (p90, ms)", width: 12, height: 6,
            left: Object.entries(props.functions).map(([name, fn]) => fn.metricDuration({ period: cdk.Duration.minutes(5), statistic: "p90", label: name })),
          }),
        ],
        [
          new cloudwatch.GraphWidget({
            title: "Warning lead time, LIVE alerts (hours before first frost-prone hour)", width: 12, height: 6,
            left: [
              new cloudwatch.Metric({ namespace: "PalaAlert", metricName: "AlertLeadHours", statistic: "Average", period: cdk.Duration.days(1), label: "Sent: average" }),
              new cloudwatch.Metric({ namespace: "PalaAlert", metricName: "AlertLeadHours", statistic: "Minimum", period: cdk.Duration.days(1), label: "Sent: shortest" }),
              new cloudwatch.Metric({ namespace: "PalaAlert", metricName: "ConfirmLeadHours", statistic: "Average", period: cdk.Duration.days(1), label: "Confirmed: average" }),
            ],
          }),
          new cloudwatch.GraphWidget({
            title: "Phone-call alerts (Amazon Connect)", width: 12, height: 6, stacked: false,
            left: [custom("CallsStarted", "Calls started"), custom("CallsConfirmed", "Confirmed by phone (pressed 1)"),
              custom("CallsNoAnswer", "No answer / no key"), custom("CallsBlocked", "Blocked (country not allow-listed)"),
              custom("CallsFailed", "Failed")],
          }),
          new cloudwatch.GraphWidget({
            title: "Farm sensors, pumps and state bulletins", width: 12, height: 6, stacked: false,
            left: [custom("SensorReadings", "Sensor readings"), custom("VirtualReadings", "Virtual sensor published"), custom("SensorRejected", "Rejected readings"),
              custom("PumpRequests", "Auto-irrigation requests"), custom("BulletinsSent", "State bulletins")],
          }),
        ],
        [
          new cloudwatch.AlarmStatusWidget({ title: "Alarms", width: 24, height: 3, alarms: [api5xx, ...lambdaAlarms, eveningCheck] }),
        ],
      ],
    });
    }
  }
}
