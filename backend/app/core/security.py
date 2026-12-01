import time
from typing import List, Callable
import jwt
from jwt import PyJWKClient
from fastapi import HTTPException, status, Security, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from app.core.config import settings

security_bearer = HTTPBearer(auto_error=False)

class KeycloakSecurity:
    def __init__(self):
        self.jwks_client = None
        self._init_jwks()

    def _init_jwks(self):
        try:
            self.jwks_client = PyJWKClient(
                settings.KEYCLOAK_JWKS_URL,
                cache_keys=True,
                max_cached_keys=16,
                cache_jwk_set=True,
                lifespan=3600,
            )
        except Exception as e:
            print(f"[SECURITY WARNING] Failed to initialize JWKS client: {e}")

    def verify_token(self, token: str) -> dict:
        if not self.jwks_client:
            self._init_jwks()
            
        try:
            signing_key = self.jwks_client.get_signing_key_from_jwt(token)
            # Enforce RS256 algorithm and expiration validation
            decode_options = {
                "verify_signature": True,
                "verify_exp": True,
                "verify_nbf": True,
                "verify_iat": True,
                "verify_aud": False,  # Keycloak access tokens often put audience in resource_access
            }
            data = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                options=decode_options,
            )
            return data
        except jwt.ExpiredSignatureError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Keycloak JWT token has expired",
                headers={"WWW-Authenticate": "Bearer error=\"invalid_token\", error_description=\"token expired\""},
            )
        except jwt.InvalidSignatureError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid cryptographic signature on Keycloak JWT token",
                headers={"WWW-Authenticate": "Bearer error=\"invalid_token\", error_description=\"signature verification failed\""},
            )
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid Keycloak token: {str(e)}",
                headers={"WWW-Authenticate": "Bearer"},
            )

keycloak_sec = KeycloakSecurity()

async def get_current_user(auth: HTTPAuthorizationCredentials = Security(security_bearer)) -> dict:
    if not auth:
        if not settings.AUTH_ENABLED:
            return {
                "sub": "dev-bypass-lokmangal01",
                "username": "lokmangal01",
                "email": "lokmangal01@lokmangal.com",
                "roles": ["role_c_suite", "role_plant_head", "role_executive_viewer"],
                "is_c_suite": True,
                "is_plant_head": True,
                "plant_id": "lokmangal_01",
            }
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header missing. Please provide Keycloak Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = auth.credentials
    payload = keycloak_sec.verify_token(token)
    
    # Extract roles safely
    realm_access = payload.get("realm_access", {})
    roles = realm_access.get("roles", [])
    
    user_info = {
        "sub": payload.get("sub"),
        "username": payload.get("preferred_username", "unknown"),
        "email": payload.get("email"),
        "roles": roles,
        "is_c_suite": "role_c_suite" in roles or "role_executive_viewer" in roles,
        "is_plant_head": "role_plant_head" in roles or "role_executive_viewer" in roles,
        "plant_id": payload.get("plant_id", ["lokmangal_01"])[0] if isinstance(payload.get("plant_id"), list) else "lokmangal_01"
    }
    return user_info

def require_roles(allowed_roles: List[str]) -> Callable:
    """
    RBAC dependency factory.
    Enforces that the authenticated user possesses at least one of the specified roles.
    """
    async def role_checker(current_user: dict = Depends(get_current_user)) -> dict:
        user_roles = current_user.get("roles", [])
        if any(role in user_roles for role in allowed_roles) or "admin" in user_roles or "realm-admin" in user_roles:
            return current_user
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access denied: Operation requires one of {allowed_roles}. Authenticated roles: {user_roles}",
        )
    return role_checker
