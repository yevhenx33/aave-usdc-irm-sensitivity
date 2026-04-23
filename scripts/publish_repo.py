import subprocess
import os
from typing import List

def check_gitignore_for_env(repo_path: str = ".") -> bool:
    """
    Verifies that .env is explicitly ignored in .gitignore.
    """
    gitignore_path = os.path.join(repo_path, ".gitignore")
    try:
        with open(gitignore_path, "r") as f:
            lines = [line.strip() for line in f.readlines()]
            return ".env" in lines
    except FileNotFoundError:
        return False

def check_gh_cli_auth() -> bool:
    """
    Verifies that gh cli is authenticated.
    """
    result = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True)
    return result.returncode == 0

def publish_repository(repo_name: str, private: bool = True) -> bool:
    """
    Publishes the current directory as a GitHub repository using gh CLI.
    """
    visibility = "--private" if private else "--public"
    cmd = ["gh", "repo", "create", repo_name, visibility, "--source=.", "--remote=origin", "--push"]
    
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        # If it fails because it already exists, that's fine.
        if "already exists" in result.stderr.lower() or "name already exists" in result.stderr.lower():
            print(f"Repository {repo_name} already exists. Attempting to push existing branch.")
            # Just try to push
            push_result = subprocess.run(["git", "push", "-u", "origin", "main"], capture_output=True, text=True)
            if push_result.returncode != 0:
                push_result = subprocess.run(["git", "push", "-u", "origin", "master"], capture_output=True, text=True)
            return push_result.returncode == 0
            
        print(f"Failed to publish repository: {result.stderr}")
        return False
        
    print(f"Repository {repo_name} successfully published.")
    return True

if __name__ == "__main__":
    # Poka-Yoke Verification
    
    # 1. Catch the Failure Mode: Sensitive data leak
    assert check_gitignore_for_env(), "Poka-Yoke Failure: .env is not in .gitignore. Refusing to publish."
    
    # 2. Check Auth
    assert check_gh_cli_auth(), "Poka-Yoke Failure: GitHub CLI is not authenticated. Please run 'gh auth login'."

    # 3. Happy Path
    repo_name = "aave-usdc-irm-sensitivity"
    print(f"Deploying {repo_name} to GitHub...")
    success = publish_repository(repo_name, private=True)
    assert success, "Poka-Yoke Failure: Failed to publish the repository."
    
    print("Verification passed. Deterministic push complete.")
