import * as cdk from "aws-cdk-lib";
import * as cognito from "aws-cdk-lib/aws-cognito";
import { Construct } from "constructs";

export const VOLUNTEER_GROUP = "volunteers";

/** Cognito user pool for volunteers (KVK staff). Farmers never sign in. */
export class VolunteerAuth extends Construct {
  readonly userPool: cognito.UserPool;
  readonly client: cognito.UserPoolClient;
  readonly domain: cognito.UserPoolDomain;

  constructor(scope: Construct, id: string, props: { appUrl: string }) {
    super(scope, id);

    this.userPool = new cognito.UserPool(this, "Volunteers", {
      userPoolName: "pala-alert-volunteers",
      selfSignUpEnabled: false, // volunteers are invited, not self-registered
      signInAliases: { email: true },
      autoVerify: { email: true },
      standardAttributes: { email: { required: true, mutable: false } },
      passwordPolicy: { minLength: 10, requireLowercase: true, requireDigits: true, requireUppercase: false, requireSymbols: false },
      accountRecovery: cognito.AccountRecovery.EMAIL_ONLY,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    new cognito.CfnUserPoolGroup(this, "VolunteersGroup", {
      userPoolId: this.userPool.userPoolId,
      groupName: VOLUNTEER_GROUP,
      description: "Can register farmers, see alerts and start checks",
    });

    this.domain = this.userPool.addDomain("Domain", {
      cognitoDomain: { domainPrefix: `pala-alert-${cdk.Stack.of(this).account}` },
    });

    const page = `${props.appUrl}/volunteer.html`;
    this.client = this.userPool.addClient("WebClient", {
      userPoolClientName: "pala-alert-web",
      generateSecret: false, // public browser client: authorization code + PKCE
      preventUserExistenceErrors: true,
      oAuth: {
        flows: { authorizationCodeGrant: true },
        scopes: [cognito.OAuthScope.OPENID, cognito.OAuthScope.EMAIL, cognito.OAuthScope.PROFILE],
        callbackUrls: [page],
        logoutUrls: [page],
      },
      supportedIdentityProviders: [cognito.UserPoolClientIdentityProvider.COGNITO],
      idTokenValidity: cdk.Duration.hours(1),
      accessTokenValidity: cdk.Duration.hours(1),
      refreshTokenValidity: cdk.Duration.days(1),
    });
  }
}
