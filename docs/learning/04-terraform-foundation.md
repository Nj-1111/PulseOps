# AWS foundation (Terraform) - sasta hissa

Kya banta hai: 3 ECR repos (images), SQS queue + DLQ (asli queue), GitHub OIDC role (CI se image push, bina access key).
Kya NAHI banta: VPC, EKS, RDS, NAT (ye mehange hain; agle step me, short bursts me).
Cost: almost zero (ECR storage paise, SQS free tier ke andar). Phir bhi kaam ke baad `make tf-destroy`.

## 0. Pehle check
    aws --version
    terraform version          # >= 1.6
    aws sts get-caller-identity   # tumhara account ID dikhna chahiye (IAM user ka access key configured ho)

terraform nahi hai:  `sudo snap install terraform --classic`
aws configure nahi hua:  `aws configure`  (IAM user ki access key; root account key use mat karo).

## 1. Chalao
    make tf-init       # provider download (.terraform/ folder, git me nahi jaata)
    make tf-plan       # DRY RUN: "ye ye banega" list. Ise dhyan se padho, kuch bhi nahi banta
    make tf-apply      # yes likho -> asli AWS me banta hai
    cd infrastructure/terraform/foundation && terraform output

Plan me "Plan: 12 to add" jaisa kuch dikhna chahiye (+ = banega, ~ = badlega, - = hatega).

## 2. Agar OIDC provider pehle se hai
Error "EntityAlreadyExists ... OpenIDConnect provider": 
    cd infrastructure/terraform/foundation && terraform apply -var create_github_oidc_provider=false

## 3. GitHub se jodo (CI image push)
GitHub repo > Settings > Secrets and variables > Actions > **Variables** tab me do variables:
    AWS_ROLE_ARN = (terraform output github_actions_role_arn)
    AWS_REGION   = ap-south-1
Phir `apps/` me koi chhota change push karo (ya Actions tab > images > Run workflow).
Check: AWS console > ECR > pulseops-api me `sha-...` tag dikhe.

## Seekhne wali baatein
- plan/apply/destroy: Terraform pehle diff dikhata hai, phir lagata hai. State file me "kya bana hai" yaad rehta hai.
- State (terraform.tfstate) me sensitive cheezein hoti hain: git me nahi (.gitignore me hai). Delete mat karna,
  warna Terraform bhool jaata hai ki kya banaya (resources AWS me reh jaate hain, bill chalta hai).
- OIDC trust policy ka `sub` condition: sirf is repo ki main branch role le sakti hai. Ise dheela karna = security hole.
- IMMUTABLE tags: `0.1.0` dubara push nahi hoga; CI isliye git sha tag use karti hai.

## Cleanup
    make tf-destroy
