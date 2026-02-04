# Step 1: Prerequisites (Windows)

Before you can work on the project, you need to install some tools.

---

## Checklist Before Starting

- [ ] Windows 10 or 11
- [ ] GitHub account
- [ ] Access to the repository (ask Yaniv to add you)

---

## Part 1: Install Git

### 1. Download Git for Windows

Go to: https://git-scm.com/download/win

Download the **64-bit installer** and run it.

### 2. During installation, use these settings:

- Select **"Use Git from Git Bash and also from Windows Command Prompt"**
- Select **"Use bundled OpenSSH"**
- Select **"Checkout Windows-style, commit Unix-style line endings"**
- For everything else, use the defaults (just click Next)

### 3. Verify installation

Open a **new** PowerShell or Command Prompt and run:

```bash
git --version
```

You should see something like: `git version 2.43.0.windows.1`

### 4. Configure Git with your identity

Replace with your actual name and email:

```bash
git config --global user.name "Your Name"
git config --global user.email "your.email@example.com"
```

---

## Part 2: Install Python 3.11

### 1. Download Python

Go to: https://www.python.org/downloads/

Download **Python 3.11.x** (not 3.12 or 3.13 — we want 3.11 for compatibility)

### 2. Run the installer

⚠️ **IMPORTANT:** Check the box that says **"Add Python to PATH"** at the bottom of the first screen!

Then click "Install Now"

### 3. Verify installation

Open a **new** PowerShell and run:

```bash
python --version
```

You should see: `Python 3.11.x`

Also verify pip:

```bash
pip --version
```

---

## Part 3: Install Poetry (Dependency Manager)

### 1. Open PowerShell as Administrator

- Press Windows key
- Type "PowerShell"
- Right-click and select **"Run as administrator"**

### 2. Run this installation command

```powershell
(Invoke-WebRequest -Uri https://install.python-poetry.org -UseBasicParsing).Content | python -
```

### 3. Add Poetry to your PATH

Poetry installs to `%APPDATA%\Python\Scripts`. Add it to PATH:

```powershell
[Environment]::SetEnvironmentVariable("Path", $env:Path + ";$env:APPDATA\Python\Scripts", "User")
```

### 4. Close and reopen PowerShell

This refreshes your PATH.

### 5. Verify installation

```bash
poetry --version
```

You should see: `Poetry (version 1.x.x)`

---

## Part 4: Install VS Code (Recommended Editor)

### 1. Download VS Code

Go to: https://code.visualstudio.com/

Download the Windows installer and run it (use defaults).

### 2. Install helpful extensions

Open VS Code, press `Ctrl+Shift+X` to open Extensions, and install:

- **Python** (by Microsoft)
- **Pylance** (by Microsoft)
- **GitLens** (by GitKraken)
- **Ruff** (by Astral Software)

---

## Verification Checklist

Run these commands and confirm the output:

| Command | Expected Output |
|---------|-----------------|
| `git --version` | `git version 2.x.x` |
| `python --version` | `Python 3.11.x` |
| `pip --version` | `pip 23.x.x` |
| `poetry --version` | `Poetry (version 1.x.x)` |
| `code --version` | `1.x.x` |

---

## Troubleshooting

### "python is not recognized"

Python wasn't added to PATH during installation.

**Fix:** Reinstall Python and check **"Add Python to PATH"**

### "poetry is not recognized"

Close and reopen PowerShell after installing Poetry.

If still not working, manually add to PATH:

1. Press Windows key, search "Environment Variables"
2. Click "Edit the system environment variables"
3. Click "Environment Variables"
4. Under "User variables", find "Path", click Edit
5. Add: `%APPDATA%\Python\Scripts`
6. Click OK and restart PowerShell

---

## Next Step

Once all verification commands pass, proceed to: [Step 2: Clone Repository](02-clone-repository.md)

---

**Document Version:** 1.0  
**Last Updated:** January 30, 2025
