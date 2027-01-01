# Lessons: tools, containers and machines

- **The wrong version in the contract.** In a container whose package was installed long ago, the generated `contracts/openapi.json` had that old version in it, and the contract check failed. Look at the difference after generating; only your change may be in it.
- **A computer that was not offline.** A container on Docker Desktop reached a site although its name pointed nowhere, because of the proxy of the host. To try something without a network, use one made with `docker network create --internal`, and show that the site cannot be reached before trusting the result.
- **Files that are not what they seem.** In a folder that a cloud service keeps in step, there can be copies called `name 2.ext`, and files just edited may be read cut off inside a container. Never commit such copies; keep a checkout outside of such folders.
- **Tests with live programs are slow** on a busy computer. Run the files that belong to the change, and leave the whole set to the checks on GitHub.
- **Somebody else's containers.** Several checkouts share one Docker. Look at the labels and mounts of a container or a volume before removing it.
- **A release pull request stands still while it waits.** What is merged into `dev` in the meantime can bring migrations that are not in `released.txt`. Look again at the exact commit that is released.
