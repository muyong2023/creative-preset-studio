import * as cdk from "aws-cdk-lib";
import * as ec2 from "aws-cdk-lib/aws-ec2";
import * as iam from "aws-cdk-lib/aws-iam";
import * as s3 from "aws-cdk-lib/aws-s3";
import { Construct } from "constructs";

export interface StudioStackProps extends cdk.StackProps {
  /** CIDR allowed to reach the studio UI, e.g. the office VPN egress range. */
  allowedCidr: string;
  /** Git URL of this repository, cloned onto the instance at boot. */
  repoUrl: string;
  instanceType?: string;
  /** Days before generated drafts are deleted from S3. */
  outputRetentionDays?: number;
}

/**
 * Pilot deployment: one GPU instance running ComfyUI + the studio app via
 * docker compose, with generated images in S3.
 *
 * - No SSH: administration via SSM Session Manager.
 * - ComfyUI port is never exposed; only the studio UI (port 80) is, and only
 *   to `allowedCidr`.
 * - Outputs are private and served to the browser through presigned URLs.
 */
export class StudioStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props: StudioStackProps) {
    super(scope, id, props);

    const outputs = new s3.Bucket(this, "Outputs", {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      versioned: false,
      lifecycleRules: [{ prefix: "outputs/", expiration: cdk.Duration.days(props.outputRetentionDays ?? 30) }],
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    const models = new s3.Bucket(this, "Models", {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    // Single public subnet, no NAT gateway: keeps an idle pilot cheap.
    const vpc = new ec2.Vpc(this, "Vpc", {
      maxAzs: 1,
      natGateways: 0,
      subnetConfiguration: [{ name: "public", subnetType: ec2.SubnetType.PUBLIC }],
    });

    const sg = new ec2.SecurityGroup(this, "StudioSg", { vpc, description: "Creative Preset Studio UI" });
    sg.addIngressRule(ec2.Peer.ipv4(props.allowedCidr), ec2.Port.tcp(80), "Studio UI");

    const role = new iam.Role(this, "InstanceRole", {
      assumedBy: new iam.ServicePrincipal("ec2.amazonaws.com"),
      managedPolicies: [iam.ManagedPolicy.fromAwsManagedPolicyName("AmazonSSMManagedInstanceCore")],
    });
    outputs.grantReadWrite(role);
    models.grantRead(role);

    const userData = ec2.UserData.forLinux();
    userData.addCommands(
      "set -euxo pipefail",
      "cd /opt",
      `git clone ${props.repoUrl} studio`,
      "cd studio",
      "mkdir -p models/checkpoints",
      `aws s3 sync s3://${models.bucketName}/checkpoints models/checkpoints`,
      `export STORAGE=s3 S3_BUCKET=${outputs.bucketName} AWS_REGION=${this.region}`,
      "docker compose up -d --build",
    );

    const instance = new ec2.Instance(this, "GpuHost", {
      vpc,
      vpcSubnets: { subnetType: ec2.SubnetType.PUBLIC },
      instanceType: new ec2.InstanceType(props.instanceType ?? "g5.xlarge"),
      // AWS Deep Learning Base AMI: NVIDIA driver, Docker and the container toolkit preinstalled.
      machineImage: ec2.MachineImage.fromSsmParameter(
        "/aws/service/deeplearning/ami/x86_64/base-oss-nvidia-driver-gpu-ubuntu-22.04/latest/ami-id",
      ),
      securityGroup: sg,
      role,
      userData,
      requireImdsv2: true,
      blockDevices: [
        { deviceName: "/dev/sda1", volume: ec2.BlockDeviceVolume.ebs(200, { volumeType: ec2.EbsDeviceVolumeType.GP3, encrypted: true }) },
      ],
    });

    new cdk.CfnOutput(this, "StudioUrl", { value: `http://${instance.instancePublicDnsName}` });
    new cdk.CfnOutput(this, "OutputsBucket", { value: outputs.bucketName });
    new cdk.CfnOutput(this, "ModelsBucket", {
      value: models.bucketName,
      description: "Upload checkpoints to s3://<bucket>/checkpoints/ before first boot",
    });
    new cdk.CfnOutput(this, "ConnectCommand", { value: `aws ssm start-session --target ${instance.instanceId}` });
  }
}
