import * as cdk from "aws-cdk-lib";
import * as connect from "aws-cdk-lib/aws-connect";
import * as iam from "aws-cdk-lib/aws-iam";
import * as lambda from "aws-cdk-lib/aws-lambda";
import { Construct } from "constructs";

/**
 * Phone-call frost alerts with Amazon Connect.
 *
 * The notify step starts an outbound call. The flow speaks the alert (prepared by the backend as SSML
 * contact attributes) in the neural Polly voice Kajal, then: press 1 = "I will irrigate" (confirms the
 * alert through the call_response Lambda), press 2 = hear it again, no key = recorded, and the workflow
 * escalates to the volunteer on its own timeout.
 *
 * Calling India (+91) needs AWS Support to add India to the instance's country allow-list.
 */
export class PhoneCalls extends Construct {
  readonly instance: connect.CfnInstance;
  readonly flow: connect.CfnContactFlow;
  readonly phone: connect.CfnPhoneNumber;

  constructor(scope: Construct, id: string, props: { responseFn: lambda.IFunction; callers: lambda.Function[]; collectors: lambda.Function[] }) {
    super(scope, id);
    const stack = cdk.Stack.of(this);

    this.instance = new connect.CfnInstance(this, "Instance", {
      instanceAlias: `pala-alert-${stack.account}`,
      identityManagementType: "CONNECT_MANAGED",
      attributes: { inboundCalls: true, outboundCalls: true, contactflowLogs: true },
    });

    // Caller ID. An Indian number needs regulatory documents, so the demo uses a US number.
    this.phone = new connect.CfnPhoneNumber(this, "CallerId", {
      targetArn: this.instance.attrArn,
      countryCode: "US",
      type: "DID",
      description: "Pala Alert frost-alert caller ID",
    });

    new connect.CfnIntegrationAssociation(this, "ResponseLambda", {
      instanceId: this.instance.attrArn,
      integrationType: "LAMBDA_FUNCTION",
      integrationArn: props.responseFn.functionArn,
    });
    props.responseFn.addPermission("AllowConnect", {
      principal: new iam.ServicePrincipal("connect.amazonaws.com"),
      sourceArn: this.instance.attrArn,
      sourceAccount: stack.account,
    });

    const fnArn = props.responseFn.functionArn;
    const err = (next: string) => [{ NextAction: next, ErrorType: "NoMatchingError" }];
    const key = (digit: string, next: string) => ({ NextAction: next, Condition: { Operator: "Equals", Operands: [digit] } });
    const invoke = (id: string, action: string, next: string, onError: string) => ({
      Identifier: id,
      Type: "InvokeLambdaFunction",
      Parameters: {
        LambdaFunctionARN: fnArn,
        InvocationTimeLimitSeconds: "8",
        LambdaInvocationAttributes: { action },
        ResponseValidation: { ResponseType: "STRING_MAP" },
      },
      Transitions: { NextAction: next, Errors: err(onError) },
    });
    const say = (id: string, attr: string, next: string) => ({
      Identifier: id, Type: "MessageParticipant", Parameters: { SSML: `$.Attributes.${attr}` },
      Transitions: { NextAction: next, Errors: err(next) },
    });

    const content = {
      Version: "2019-10-30",
      StartAction: "voice",
      Actions: [
        {
          Identifier: "voice", Type: "UpdateContactTextToSpeechVoice",
          Parameters: { TextToSpeechVoice: "Kajal", TextToSpeechEngine: "Neural" },
          Transitions: { NextAction: "logs", Errors: err("logs") },
        },
        {
          Identifier: "logs", Type: "UpdateFlowLoggingBehavior",
          Parameters: { FlowLoggingBehavior: "Enabled" },
          Transitions: { NextAction: "ask" },
        },
        {
          Identifier: "ask", Type: "GetParticipantInput",
          Parameters: { SSML: "$.Attributes.script", InputTimeLimitSeconds: "8", StoreInput: "False" },
          Transitions: {
            NextAction: "noanswer",
            Conditions: [key("1", "confirm"), key("2", "ask2")],
            Errors: [
              { NextAction: "ask2", ErrorType: "InputTimeLimitExceeded" },
              { NextAction: "ask2", ErrorType: "NoMatchingCondition" },
              { NextAction: "noanswer", ErrorType: "NoMatchingError" },
            ],
          },
        },
        {
          Identifier: "ask2", Type: "GetParticipantInput",
          Parameters: { SSML: "$.Attributes.repeat", InputTimeLimitSeconds: "8", StoreInput: "False" },
          Transitions: {
            NextAction: "noanswer",
            Conditions: [key("1", "confirm")],
            Errors: [
              { NextAction: "noanswer", ErrorType: "InputTimeLimitExceeded" },
              { NextAction: "noanswer", ErrorType: "NoMatchingCondition" },
              { NextAction: "noanswer", ErrorType: "NoMatchingError" },
            ],
          },
        },
        invoke("confirm", "confirm", "thanks", "noanswer"),
        say("thanks", "thanks", "end"),
        invoke("noanswer", "no_answer", "bye", "bye"),
        say("bye", "bye", "end"),
        { Identifier: "end", Type: "DisconnectParticipant", Parameters: {}, Transitions: {} },
      ],
    };

    this.flow = new connect.CfnContactFlow(this, "AlertFlow", {
      instanceArn: this.instance.attrArn,
      name: "Pala frost alert call",
      description: "Speaks the frost alert; press 1 to confirm irrigation, 2 to repeat.",
      type: "CONTACT_FLOW",
      state: "ACTIVE",
      content: stack.toJsonString(content),
    });

    // Phone numbers are only accepted and stored while calls are actually possible.
    for (const fn of props.collectors) fn.addEnvironment("CALLS_ENABLED", "true");
    for (const fn of props.callers) {
      fn.addEnvironment("CONNECT_INSTANCE_ID", this.instance.attrId);
      // arn:aws:connect:<region>:<account>:instance/<instance id>/contact-flow/<flow id>
      fn.addEnvironment("CONNECT_FLOW_ID", cdk.Fn.select(3, cdk.Fn.split("/", this.flow.attrContactFlowArn)));
      fn.addEnvironment("CONNECT_SOURCE_NUMBER", this.phone.attrAddress);
      fn.addToRolePolicy(new iam.PolicyStatement({
        actions: ["connect:StartOutboundVoiceContact"],
        resources: [`${this.instance.attrArn}/contact/*`],
      }));
    }
  }
}
