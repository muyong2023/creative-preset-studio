#!/usr/bin/env node
import * as cdk from "aws-cdk-lib";
import { StudioStack } from "../lib/studio-stack";

const app = new cdk.App();

const allowedCidr = app.node.tryGetContext("allowedCidr");
const repoUrl = app.node.tryGetContext("repoUrl");
if (!allowedCidr || !repoUrl) {
  throw new Error("Usage: cdk deploy -c allowedCidr=203.0.113.0/24 -c repoUrl=https://github.com/<you>/creative-preset-studio");
}

new StudioStack(app, "CreativePresetStudio", {
  allowedCidr,
  repoUrl,
  instanceType: app.node.tryGetContext("instanceType"),
  env: { account: process.env.CDK_DEFAULT_ACCOUNT, region: process.env.CDK_DEFAULT_REGION },
});
