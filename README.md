# django-production-grade-app-aws

Le **code** de l'application Django du projet *DevOps 60 jours*, et le pipeline qui construit son image Docker.

## Les trois dépôts du projet

| Dépôt | Contenu |
|---|---|
| 🏗️ [`django-production-grade-infrastructure-aws`](https://github.com/ndongchrist/django-production-grade-infrastructure-aws) | Terraform : réseau, cluster EKS, ECR et ArgoCD |
| 🐍 **`django-production-grade-app-aws`** (ce dépôt) | Le code Django, le Dockerfile, le pipeline CI |
| 📦 [`django-production-grade-gitops-aws`](https://github.com/ndongchrist/django-production-grade-gitops-aws) | Ce qui tourne dans le cluster : chart Helm, réglages dev et prod, applications ArgoCD |

## Ce que fait le pipeline (`.github/workflows/ci-cd.yml`)

À chaque push sur `main` :

1. **Tests** Django
2. **Build** de l'image Docker, poussée dans Amazon ECR avec le SHA du commit comme étiquette
3. **DEV** : le nouveau tag est écrit dans `environments/dev/values.yaml` du dépôt GitOps → ArgoCD déploie la dev
4. **PROD** : une pull request de promotion est ouverte dans le dépôt GitOps → la fusionner déploie la prod

Le pipeline n'a **aucun accès au cluster** : il pousse une image dans ECR et écrit dans Git. C'est ArgoCD qui déploie.

## Configuration nécessaire

| Type | Nom | Valeur |
|---|---|---|
| Variable | `AWS_DEPLOY_ROLE_ARN` | ARN du rôle IAM `github-actions-deploy` (voir `iam-deploy-policy.json` et `iam-trust-policy.json`) |
| Secret | `GITOPS_TOKEN` | Jeton GitHub limité au dépôt GitOps (Contents + Pull requests en écriture) |

## Les guides du cours

| Jour | Sujet | Guide |
|---|---|---|
| 52 | CI/CD Django vers EKS | [docs/jour-52.md](docs/jour-52.md) |
| 54 | Empaqueter l'application avec Helm | [docs/jour-54.md](docs/jour-54.md) |
| 55 | GitOps avec ArgoCD | [README du dépôt GitOps](https://github.com/ndongchrist/django-production-grade-gitops-aws#readme) |

> Depuis le jour 55, le chart Helm vit dans le dépôt GitOps : le dossier `chart/` de ce dépôt a été supprimé.
