"""Validate Cognito ID tokens in the API. No request can select a development mode."""

import os
from functools import lru_cache

import jwt
from fastapi import Header, HTTPException, Request


@lru_cache(maxsize=2)
def keys(issuer):
    return jwt.PyJWKClient(issuer + "/.well-known/jwks.json", timeout=5)


def verify(token):
    issuer = (
        f"https://cognito-idp.{os.environ['AWS_REGION']}.amazonaws.com/{os.environ['USER_POOL_ID']}"
    )
    try:
        key = keys(issuer).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            issuer=issuer,
            audience=os.environ["CLIENT_ID"],
            options={"require": ["exp", "iat", "sub", "aud", "iss", "token_use"]},
        )
        if claims["token_use"] == "id" and claims["sub"]:
            return claims["sub"]
    except jwt.PyJWTError:
        pass
    raise HTTPException(401, "Sign in again.")


def owner(request: Request, authorization: str = Header(default="")):
    if authorization.startswith("Bearer "):
        token = authorization[7:]
        if request.app.state.store.cloud:
            return verify(token)
        if (
            token == "local"
            and request.client
            and request.client.host in ("127.0.0.1", "::1", "testclient")
        ):
            return "local-cook"
    raise HTTPException(401, "Sign in to continue.")
