# Jour 52/60 — CI/CD Django : de `git push` à la production sur Amazon EKS

## 🎯 Objectif

Construire un vrai pipeline de livraison continue : à chaque `git push` sur `main`,
l'application Django est **testée**, empaquetée dans une **image Docker**, envoyée dans **Amazon ECR**,
puis **déployée sur Kubernetes (EKS)**. Et si le déploiement échoue, le pipeline **revient tout seul**
à la version précédente.

⏱️ Durée : environ 1 h 30 · 💰 Coût : celui du cluster EKS du jour 50 (≈ 0,25 à 0,35 $/heure) — pense à tout supprimer à la fin !

## 🧩 Ce qu'on construit

```
  git push
     │
     ▼
┌─────────────────── GitHub Actions ───────────────────┐
│                                                       │
│  1. Tests      →  2. Build & push   →  3. Déploiement │
│  (Django)         (Docker → ECR)       (EKS)          │
│                                          │            │
│                                   échec ? → rollback  │
└───────────────────────────────────────────────────────┘
     │ OIDC (aucune clé)                │
     ▼                                  ▼
  Amazon ECR  ─── image ──────────►  Cluster EKS ──► Load balancer ──► 🌍 navigateur
```

## ✅ Prérequis

- **Le cluster EKS et le dépôt ECR du jour 50** : `terraform apply` dans le dossier `infra/` du jour 50
  (cluster `devops60-eks`, dépôt ECR `django-app`, région `eu-west-3`).
- **Le fournisseur d'identité GitHub du jour 51** dans IAM (`token.actions.githubusercontent.com`).
- `kubectl` connecté au cluster :
  ```bash
  aws eks update-kubeconfig --name devops60-eks --region eu-west-3
  kubectl get nodes
  ```
- Docker installé sur ta machine (pour le test local, facultatif).

## 📁 Structure du dépôt

```
devops60-django-cicd/
├── app/                      # l'application Django
│   ├── config/               # réglages et URLs
│   ├── core/                 # vues et tests
│   ├── Dockerfile
│   └── requirements.txt
├── k8s/
│   ├── deployment.yaml       # comment faire tourner l'application
│   └── service.yaml          # comment l'exposer sur Internet
├── iam-deploy-policy.json    # permissions du rôle GitHub Actions
└── .github/workflows/
    └── ci-cd.yml             # le pipeline
```

---

## Étape 1 — Découvrir l'application

Une application Django volontairement minimale, pour se concentrer sur le pipeline :

| URL | Rôle |
|---|---|
| `/` | Une page qui affiche la **version déployée** (le début du commit Git) et le **nom du pod** qui répond |
| `/health/` | Répond `{"status": "ok"}` : Kubernetes l'appelle pour savoir si l'application va bien |

Les réglages sensibles (`DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`) sont lus depuis
des **variables d'environnement**, jamais écrits en dur dans le code.

Lance les tests en local :

```bash
cd app
pip install -r requirements.txt
python manage.py test
```

## Étape 2 — Le Dockerfile

Trois bonnes pratiques à retenir :

1. **Copier `requirements.txt` avant le reste du code** : Docker met cette étape en cache,
   donc les dépendances ne sont réinstallées que si elles changent. Les builds sont beaucoup plus rapides.
2. **Ne jamais tourner en root** : on crée un utilisateur `appuser`. Si l'application est piratée,
   l'attaquant a beaucoup moins de pouvoir.
3. **Gunicorn**, pas `runserver` : le serveur intégré de Django est fait pour le développement, pas pour la production.

Test local (facultatif) :

```bash
docker build -t django-app ./app
docker run -p 8000:8000 django-app
# ouvre http://localhost:8000
```

## Étape 3 — Le namespace Kubernetes

Un **namespace** est un espace isolé dans le cluster. On en crée un pour notre application :

```bash
kubectl create namespace django
```

> 💡 On le crée **une seule fois, à la main**. Pourquoi ? Parce qu'on va donner au pipeline
> des droits **limités à ce namespace** : il pourra déployer dans `django`, mais rien toucher d'autre.

## Étape 4 — Le rôle IAM de déploiement (console AWS)

Comme au jour 51, GitHub Actions se connecte à AWS **sans clé**, grâce à OIDC.
On crée un nouveau rôle, dédié au déploiement de ce dépôt.

1. **IAM** → **Roles** → **Create role**
2. **Trusted entity type** : **Web identity**
3. **Identity provider** : `token.actions.githubusercontent.com` · **Audience** : `sts.amazonaws.com`
4. **GitHub organization** : ton nom d'utilisateur GitHub
5. **GitHub repository** : `devops60-django-cicd` · **GitHub branch** : `main`
6. **Next** → ne coche aucune permission pour l'instant → **Next**
7. **Role name** : `github-actions-deploy` → **Create role**

Ajoute maintenant les permissions exactes dont le pipeline a besoin :

8. Ouvre le rôle → onglet **Permissions** → **Add permissions** → **Create inline policy**
9. Choisis l'éditeur **JSON** et colle le contenu de `iam-deploy-policy.json`,
   en remplaçant **les deux** `ACCOUNT_ID` par ton numéro de compte AWS (12 chiffres, en haut à droite de la console)
10. **Next** → nom : `deploy-django` → **Create policy**
11. **Copie l'ARN du rôle**

Ce que contient cette politique :

| Permission | Pourquoi |
|---|---|
| `ecr:GetAuthorizationToken` | Se connecter au registre ECR |
| `ecr:PutImage`, `UploadLayerPart`… | Pousser l'image, **uniquement** dans le dépôt `django-app` |
| `eks:DescribeCluster` | Trouver l'adresse du cluster, **uniquement** `devops60-eks` |

> 🔐 **Moindre privilège** : le pipeline ne peut ni supprimer d'image, ni créer de serveur,
> ni toucher à un autre cluster. Juste ce qu'il faut pour déployer, rien de plus.

## Étape 5 — Autoriser le rôle dans Kubernetes (console AWS)

⚠️ **Le point qui surprend tout le monde** : les permissions IAM donnent accès à **AWS**,
mais **pas à l'intérieur** de Kubernetes. Avec seulement l'étape 4, le pipeline trouverait le cluster…
puis se ferait refuser `kubectl apply`. Il faut aussi l'autoriser **dans** le cluster, avec une *access entry*.

1. **EKS** → **Clusters** → `devops60-eks` → onglet **Access**
2. Section **IAM access entries** → **Create access entry**
3. **IAM principal ARN** : l'ARN du rôle `github-actions-deploy` · **Type** : **Standard** → **Next**
4. **Policy name** : `AmazonEKSEditPolicy`
5. **Access scope** : **Kubernetes namespace** → saisis `django` → **Add policy**
6. **Next** → **Create**

> 💡 `AmazonEKSEditPolicy` limitée au namespace `django` : le pipeline peut créer et modifier
> des Deployments et des Services **dans `django` uniquement**. Il ne peut pas toucher au reste du cluster.

## Étape 6 — Les manifestes Kubernetes

### `k8s/deployment.yaml`

| Élément | Explication |
|---|---|
| `replicas: 2` | Deux copies de l'application : si une tombe, l'autre répond |
| `image: IMAGE_PLACEHOLDER` | Un « trou » que le pipeline remplit avec l'image exacte du commit |
| `APP_VERSION` | La version affichée sur la page, pour voir chaque déploiement en direct |
| `readinessProbe` | « Es-tu prêt ? » Tant que `/health/` ne répond pas, le pod ne reçoit aucun visiteur |
| `livenessProbe` | « Es-tu vivant ? » Si `/health/` ne répond plus, Kubernetes redémarre le pod |
| `maxUnavailable: 0` | Pendant une mise à jour, on n'arrête **jamais** un ancien pod avant que le nouveau soit prêt : **zéro interruption** |
| `revisionHistoryLimit: 5` | On garde les 5 dernières versions pour pouvoir revenir en arrière |

### `k8s/service.yaml`

Un Service de type `LoadBalancer` : AWS crée automatiquement un load balancer public
qui envoie le trafic du port 80 vers le port 8000 des pods.

## Étape 7 — Configurer GitHub

1. Crée le dépôt GitHub **`devops60-django-cicd`** (le nom doit correspondre exactement au rôle)
2. **Settings** → **Secrets and variables** → **Actions** → onglet **Variables** → **New repository variable**
   - **Name** : `AWS_DEPLOY_ROLE_ARN`
   - **Value** : l'ARN copié à l'étape 4

## Étape 8 — Le pipeline expliqué

Le fichier `.github/workflows/ci-cd.yml` contient trois jobs qui s'enchaînent :

### Job 1 — Tests
Installe Python et les dépendances, puis lance `python manage.py test`.
**Si un test échoue, tout s'arrête** : du code cassé n'atteint jamais la production.

### Job 2 — Build et push
Se connecte à AWS via OIDC, puis à ECR, construit l'image et la pousse avec comme étiquette
**le SHA du commit** (par exemple `django-app:3f9a2c1…`).

> 💡 **Pourquoi pas `latest` ?** Avec `latest`, impossible de savoir quelle version tourne réellement,
> ni de revenir précisément en arrière. Avec le SHA, chaque image correspond à **un commit précis** : traçabilité totale.

### Job 3 — Déploiement
1. `aws eks update-kubeconfig` : configure `kubectl` pour parler au cluster
2. `sed` remplace les « trous » du manifeste par la vraie image et la version
3. `kubectl apply -f k8s/` : envoie les manifestes au cluster
4. `kubectl rollout status` : **attend** que les nouveaux pods soient prêts (2 minutes maximum)
5. 🚨 **Si l'attente échoue**, l'étape de rollback lance `kubectl rollout undo` : retour automatique à la version précédente
6. Si tout va bien, l'adresse de l'application s'affiche dans le **résumé** de l'exécution

### Les détails qui comptent

- `permissions: id-token: write` : indispensable pour OIDC (voir jour 51)
- `concurrency` : jamais deux déploiements en même temps
- Sur une **pull request**, seul le job de tests tourne : on vérifie le code sans déployer

---

## 🚀 Démo 1 — Le premier déploiement

```bash
git init && git add . && git commit -m "Jour 52 : pipeline CI/CD Django"
git branch -M main
git remote add origin https://github.com/TON_UTILISATEUR/devops60-django-cicd.git
git push -u origin main
```

Onglet **Actions** : regarde les trois jobs s'enchaîner. À la fin, le résumé affiche l'adresse.
Le load balancer peut mettre 2 à 3 minutes avant de répondre. Tu peux aussi la retrouver avec :

```bash
kubectl get svc django-app -n django
```

Ouvre l'adresse : la page affiche la version (le début du commit) et le nom du pod.
**Rafraîchis plusieurs fois** : le nom du pod change, car le load balancer répartit le trafic entre les deux copies.

## 🔄 Démo 2 — Livrer une nouvelle version

Modifie le titre dans `app/core/views.py` et dans `app/core/tests.py` (sinon le test échoue !), puis :

```bash
git commit -am "Nouveau titre"
git push
```

Pendant le déploiement, observe le remplacement progressif des pods :

```bash
kubectl get pods -n django -w
```

Rafraîchis la page : nouveau titre, nouvelle version, **sans aucune coupure**.

## 🚨 Démo 3 — Le déploiement raté et le rollback automatique

On va casser l'application **d'une façon que les tests ne détectent pas** : dans `app/Dockerfile`,
change le port de gunicorn de `8000` à `8080`.

```bash
git commit -am "Bug : mauvais port"
git push
```

Que se passe-t-il ?
1. ✅ Les tests passent (ils n'utilisent pas Docker)
2. ✅ L'image est construite et poussée
3. ❌ Les nouveaux pods démarrent, mais `/health/` ne répond pas sur le port 8000 : ils ne sont **jamais prêts**
4. ⏱️ Au bout de 2 minutes, `rollout status` abandonne
5. 🚨 Le rollback automatique remet l'ancienne version

**Pendant tout ce temps, le site est resté en ligne** grâce à `maxUnavailable: 0` :
les anciens pods n'ont jamais été arrêtés. Vérifie l'historique :

```bash
kubectl rollout history deployment/django-app -n django
```

Remets le port `8000` et pousse pour corriger.

> 🧠 **La leçon** : « ça passe les tests » ne veut pas dire « ça marche en production ».
> Les probes et le rollback automatique sont le filet de sécurité.

## 🔍 Démo 4 — Une pull request

```bash
git checkout -b ma-fonctionnalite
# modifie quelque chose dans app/
git commit -am "Ma fonctionnalité" && git push -u origin ma-fonctionnalite
```

Ouvre une pull request : **seuls les tests** s'exécutent, rien n'est déployé.
On ne fusionne dans `main` que si c'est vert.

---

## 🛠️ Erreurs fréquentes

| Erreur | Cause | Solution |
|---|---|---|
| `Not authorized to perform sts:AssumeRoleWithWebIdentity` | Nom du dépôt ou de l'utilisateur différent de celui du rôle | Vérifie la politique de confiance du rôle (majuscules comprises) |
| `AccessDeniedException` sur `eks:DescribeCluster` | `ACCOUNT_ID` non remplacé, ou mauvais nom de cluster | Corrige la politique inline du rôle |
| `denied: User ... is not authorized to perform: ecr:...` | Mauvais nom de dépôt ECR dans la politique | Le dépôt doit s'appeler `django-app` |
| `You must be logged in to the server` / `Unauthorized` | Access entry EKS manquante (étape 5) | Crée l'access entry pour le rôle |
| `namespaces "django" not found` | Le namespace n'existe pas | `kubectl create namespace django` |
| `forbidden: ... cannot create resource ... in namespace "default"` | Un manifeste sans `namespace: django` | Ajoute le namespace dans le manifeste |
| `Bad Request (400)` dans le navigateur | `ALLOWED_HOSTS` trop restrictif | Laisse `*` pour la démo |
| Pods en `ImagePullBackOff` | L'image n'existe pas dans ECR | Vérifie que le job 2 a réussi |
| `rollout status` expire | Les probes échouent | `kubectl describe pod -n django <pod>` et `kubectl logs -n django <pod>` |

## 📝 Exercices

1. **Trois copies** : passe à `replicas: 3`, pousse, et vérifie avec `kubectl get pods -n django`.
2. **Un nouveau test** : ajoute une page `/a-propos/` avec son test. Pousse d'abord le test **sans** la page : que se passe-t-il dans le pipeline ?
3. **Variable d'environnement** : affiche sur la page un message lu depuis une variable `APP_MESSAGE`, définie dans `deployment.yaml`.
4. **Moindre privilège** : depuis le pipeline, essaie `kubectl get pods -n kube-system`. Pourquoi est-ce refusé ?

## 🧹 Nettoyage — dans cet ordre !

Le load balancer a été créé par **Kubernetes**, pas par Terraform. Supprime-le d'abord,
sinon `terraform destroy` restera bloqué sur la suppression du VPC.

```bash
kubectl delete namespace django   # supprime l'application ET le load balancer
# attends 1 à 2 minutes
cd ../infra && terraform destroy  # dossier infra/ du jour 50
```

Le rôle IAM `github-actions-deploy` est gratuit : tu peux le garder pour la suite.
Pense seulement à recréer l'**access entry** (étape 5) et le **namespace** (étape 3) quand tu recrées le cluster.

## 🔜 Prochaine étape

Nos manifestes Kubernetes sont écrits « à la main » et on bricole les valeurs avec `sed`.
Demain, on passe à **Helm** pour empaqueter l'application proprement, avec des réglages différents pour la dev et la prod.
