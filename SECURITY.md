# Security Policy

## Supported versions

公開後は、最新の5.xリリースをセキュリティ修正の対象とします。

## Reporting a vulnerability

脆弱性の詳細を公開Issueに記載しないでください。GitHubの
[Private vulnerability reporting](https://github.com/animede/momo-song-v5/security/advisories/new)
を使用し、影響範囲、再現手順、可能であれば緩和案を送ってください。

## Deployment scope

Momo Song v5には、ユーザー認証、リクエスト回数制限、マルチテナント分離はありません。
既定の`127.0.0.1`待受のまま利用し、インターネットへ直接公開しないでください。
外部公開が必要な場合は、認証、TLS、リクエストサイズ・回数制限を設けた
リバースプロキシの内側に配置してください。
