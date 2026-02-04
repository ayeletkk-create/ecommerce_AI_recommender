# Step 3: Install Dependencies

This guide shows you how to set up the Python environment for the project.

---

## Prerequisites

Before starting, make sure you have completed:

- [x] [Step 1: Prerequisites](01-prerequisites-windows.md)
- [x] [Step 2: Clone Repository](02-clone-repository.md)

---

## Instructions

### 1. Open the Project Folder

Open PowerShell and navigate to the project:

```bash
cd C:\projects\ecommerce-ai-recommender
```

---

### 2. Install Project Dependencies

Run this command:

```bash
poetry install
```

This will:
- Create a virtual environment
- Install all required Python packages
- Set up the project for development

Wait for it to finish (may take 2-3 minutes).

---

### 3. Activate the Virtual Environment

```bash
poetry shell
```

You should see the prompt change to show `(ecommerce-ai-recommender-py3.11)` or similar.

---

### 4. Verify Installation

```bash
python --version
```

Should show: `Python 3.11.x`

```bash
pip list
```

Should show a list of installed packages.

---

## ✅ Done Checklist

- [ ] `poetry install` completed without errors
- [ ] `poetry shell` activated the environment
- [ ] `python --version` shows 3.11.x

---

## Troubleshooting

### Error: "poetry is not recognized"

Go back to [Step 1: Prerequisites](01-prerequisites-windows.md) and complete "Part 3: Install Poetry".

### Error during `poetry install`

Try these steps:

1. Delete the lock file and retry:
   ```bash
   del poetry.lock
   poetry install
   ```

2. If still failing, share the error message in the team chat.

---

## Report Back

Once complete, message the team chat:

> "Step 3 done. Dependencies installed and environment activated."

---

## Next Step

You're ready to start coding! 🎉

Open the project in VS Code:

```bash
code .
```

---

**Document Version:** 1.0  
**Last Updated:** January 30, 2025
