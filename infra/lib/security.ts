import * as cdk from "aws-cdk-lib";
import * as apigw from "aws-cdk-lib/aws-apigateway";
import * as budgets from "aws-cdk-lib/aws-budgets";
import * as wafv2 from "aws-cdk-lib/aws-wafv2";
import { Construct } from "constructs";

export const WEB_ACL_NAME = "pala-alert-api";

/** AWS WAF in front of the API stage, and an AWS Budgets alert on monthly spend. */
export class SecurityGuards extends Construct {
  readonly webAcl?: wafv2.CfnWebACL;

  constructor(scope: Construct, id: string, props: { api: apigw.RestApi; alertEmail?: string; monthlyBudgetUsd: number; withWaf?: boolean }) {
    super(scope, id);
    const visibility = (name: string) => ({ cloudWatchMetricsEnabled: true, sampledRequestsEnabled: true, metricName: name });
    const managed = (name: string, priority: number) => ({
      name,
      priority,
      overrideAction: { none: {} },
      statement: { managedRuleGroupStatement: { vendorName: "AWS", name } },
      visibilityConfig: visibility(name),
    });

    // A web ACL is billed every hour it exists (~$9 a month here), so a paused stack leaves WAF out.
    if (props.withWaf !== false) {
    this.webAcl = new wafv2.CfnWebACL(this, "ApiWebAcl", {
      name: WEB_ACL_NAME,
      scope: "REGIONAL",
      defaultAction: { allow: {} },
      visibilityConfig: visibility("pala-alert-api"),
      rules: [
        {
          name: "RateLimitPerIp",
          priority: 0,
          action: { block: {} },
          statement: { rateBasedStatement: { limit: 300, evaluationWindowSec: 300, aggregateKeyType: "IP" } },
          visibilityConfig: visibility("RateLimitPerIp"),
        },
        managed("AWSManagedRulesCommonRuleSet", 1),
        managed("AWSManagedRulesKnownBadInputsRuleSet", 2),
      ],
    });

    const stage = props.api.deploymentStage;
    const association = new wafv2.CfnWebACLAssociation(this, "ApiWebAclAssociation", {
      resourceArn: `arn:aws:apigateway:${cdk.Stack.of(this).region}::/restapis/${props.api.restApiId}/stages/${stage.stageName}`,
      webAclArn: this.webAcl.attrArn,
    });
    association.node.addDependency(stage);
    }

    if (props.alertEmail) {
      const subscriber = { subscriptionType: "EMAIL", address: props.alertEmail };
      new budgets.CfnBudget(this, "MonthlyBudget", {
        budget: {
          budgetName: "pala-alert-monthly",
          budgetType: "COST",
          timeUnit: "MONTHLY",
          budgetLimit: { amount: props.monthlyBudgetUsd, unit: "USD" },
        },
        notificationsWithSubscribers: [
          {
            notification: { notificationType: "ACTUAL", comparisonOperator: "GREATER_THAN", threshold: 80, thresholdType: "PERCENTAGE" },
            subscribers: [subscriber],
          },
          {
            notification: { notificationType: "FORECASTED", comparisonOperator: "GREATER_THAN", threshold: 100, thresholdType: "PERCENTAGE" },
            subscribers: [subscriber],
          },
        ],
      });
    } else {
      cdk.Annotations.of(this).addWarningV2("pala:budget", "No alertEmail given: the AWS Budgets alert was not created.");
    }
  }
}
