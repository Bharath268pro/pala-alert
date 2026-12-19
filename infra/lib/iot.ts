import * as cdk from "aws-cdk-lib";
import * as iam from "aws-cdk-lib/aws-iam";
import * as iot from "aws-cdk-lib/aws-iot";
import * as lambda from "aws-cdk-lib/aws-lambda";
import { Construct } from "constructs";

/** AWS IoT Core: farm sensor telemetry -> Lambda, and device-shadow permissions for auto-irrigation. */
export class FarmIot extends Construct {
  constructor(scope: Construct, id: string, props: { ingestFn: lambda.IFunction; shadowWriters: lambda.IFunction[]; thingAdmins: lambda.IFunction[]; publishers?: lambda.IFunction[] }) {
    super(scope, id);
    const stack = cdk.Stack.of(this);

    const rule = new iot.CfnTopicRule(this, "TelemetryRule", {
      ruleName: "pala_farm_telemetry",
      topicRulePayload: {
        description: "Farm sensor readings to the Pala Alert ingest Lambda",
        sql: "SELECT *, topic(3) AS farmer_id, timestamp() AS received_ms FROM 'pala/farms/+/telemetry'",
        awsIotSqlVersion: "2016-03-23",
        ruleDisabled: false,
        actions: [{ lambda: { functionArn: props.ingestFn.functionArn } }],
      },
    });
    props.ingestFn.addPermission("AllowIotRule", {
      principal: new iam.ServicePrincipal("iot.amazonaws.com"),
      sourceArn: rule.attrArn,
      sourceAccount: stack.account,
    });

    const thingArn = `arn:aws:iot:${stack.region}:${stack.account}:thing/farm-*`;
    const endpoint = new iam.PolicyStatement({ actions: ["iot:DescribeEndpoint"], resources: ["*"] });
    for (const fn of props.shadowWriters) {
      fn.addToRolePolicy(endpoint);
      fn.addToRolePolicy(new iam.PolicyStatement({ actions: ["iot:UpdateThingShadow", "iot:GetThingShadow"], resources: [thingArn] }));
    }
    const telemetryTopic = `arn:aws:iot:${stack.region}:${stack.account}:topic/pala/farms/*/telemetry`;
    for (const fn of props.publishers ?? []) {
      fn.addToRolePolicy(endpoint);
      fn.addToRolePolicy(new iam.PolicyStatement({ actions: ["iot:Publish"], resources: [telemetryTopic] }));
    }
    for (const fn of props.thingAdmins) {
      fn.addToRolePolicy(endpoint);
      fn.addToRolePolicy(new iam.PolicyStatement({ actions: ["iot:CreateThing", "iot:DescribeThing", "iot:GetThingShadow"], resources: [thingArn] }));
    }
  }
}
