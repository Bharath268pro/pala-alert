#!/usr/bin/env node
import * as cdk from "aws-cdk-lib";
import { PalaAlertStack } from "../lib/pala-stack";

const app = new cdk.App();
new PalaAlertStack(app, "PalaAlert", {
  env: { account: process.env.CDK_DEFAULT_ACCOUNT, region: "us-east-1" },
  description: "Pala Alert: frost warnings for farmers (Winter Hacks 2026)",
});
