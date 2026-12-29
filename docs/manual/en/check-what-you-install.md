<!-- covers:  -->
# Check what you install

The installer is a script from the internet, and edablo is a Docker image from the internet. This chapter shows how to look at both before you trust them. None of it is required: the normal installation works without these steps. They are for people who like to check, and for companies that have to.

Every command here is for a terminal on your server. If you installed [without a terminal](own-server.md), only the parts about the image apply to you.

## 1. Read the script first

Download the script without running it:

```
curl -fsSL https://edablo.com/install.sh -o install.sh
less install.sh
```

The beginning says in plain words what the script does and in which order. Nothing runs until you start it yourself.

Then compare it with the one in the public repository:

```
curl -fsSL https://raw.githubusercontent.com/edablo/edablo/main/site/install.sh -o install-repo.sh
diff install.sh install-repo.sh && echo "The same"
```

If they differ, `diff` shows the lines. After a change the website can be ahead of the repository for a short time. If you cannot explain a difference, do not run the script, and [tell us](support.md).

When you are satisfied, start the file you have read:

```
sh install.sh
```

## 2. See which image it is

The script downloads the image of edablo and prints its **digest**, before it uses anything from it:

```
Digest    sha256:2a2bda28870c...
```

A digest is a fingerprint of the content. Two images with the same digest are the same, byte by byte. The digests of every version from 1.2.0 on are in the text of its [release](https://github.com/edablo/edablo/releases), so you can compare.

## 3. Check who built it

From version 1.2.0 on, the images are signed. The signature says: this digest was built on GitHub, by the release workflow of the public repository `edablo/edablo`, from the tag of that version. There is no secret key that somebody could steal: GitHub confirms each build itself, and the signatures are written into a public log. (The technical name is *build provenance* or *artifact attestation*.)

The signature proves where the image comes from. It does not prove that the program has no mistakes.

**During the installation.** The program that checks such signatures is called [cosign](https://docs.sigstore.dev/cosign/system_config/installation/).

| On your server | What the installer does |
|---|---|
| cosign 3 or newer is there | It checks the signature. If it is wrong or missing, the installation stops before anything from the image runs |
| No cosign | It says in one line that the signature was not checked, and goes on |
| You set `EDABLO_VERIFY=1` | It always checks. Without cosign on the server it uses the Docker image of cosign, so you install nothing |
| You set `EDABLO_VERIFY=0` | It does not check |

To insist on the check:

```
EDABLO_VERIFY=1 sh install.sh
```

**By hand, at any time.** This needs only Docker, no account and no other program. Put the version you want to check in the first line:

```
VERSION=1.2.0
sudo docker run --rm ghcr.io/sigstore/cosign/cosign:v3.1.7 verify-attestation \
  --type slsaprovenance1 \
  --certificate-identity "https://github.com/edablo/edablo/.github/workflows/release-image.yml@refs/tags/v$VERSION" \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  "ghcr.io/edablo/edablo:$VERSION" > /dev/null && echo "The signature is valid"
```

The last line must be `The signature is valid`. If you read `no matching attestations`, the image has no signature from us: do not use it. Versions up to 1.1.0 are older than the signatures and give the same answer.

With the [GitHub program `gh`](https://cli.github.com/) you can ask the same question. It needs a GitHub account:

```
gh attestation verify oci://ghcr.io/edablo/edablo:1.2.0 --repo edablo/edablo
```

## 4. Install exactly one image

A version name such as `stable` moves with every release. A digest never moves. Take the digest from the text of the release and give it to the installer:

```
EDABLO_VERSION=sha256:PUT-THE-DIGEST-HERE sh install.sh
```

Docker then refuses every other content. The installer writes the version and the digest together into the file `.env`, for example `EDABLO_VERSION=1.2.0@sha256:...`, so every later start uses the same image.

If you use the converter for large 3D models, it is a second image with its own digest. Write it into `.env` yourself: `EDABLO_CAD_IMAGE=ghcr.io/edablo/edablo:1.2.0-cad@sha256:...`

To update later, put the new version and its digest there, both together.

## 5. Check an update

`./update.sh` in the folder of the installation makes this check by itself, before anything out of the new image runs. By hand:

```
sudo docker compose pull && ./verify.sh && sudo docker compose up -d
```

`verify.sh` checks the image that was just downloaded. If the signature is wrong or missing, it stops, and the new version is not started. The script is in the folder from version 1.2.0 on. Make a backup before every update, as the [self-hosted guide](../../../selfhosted/README.md) says.

## What is not covered

- The other programs of the installation (Postgres, Baserow, Caddy, Gotenberg and the route server) come from their own makers. edablo names an exact version of each, but does not sign them.
- An image you built yourself has no signature from us. The installer says so and goes on.
