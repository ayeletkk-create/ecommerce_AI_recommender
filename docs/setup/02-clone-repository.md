# Step 2: Clone the Repository

This guide shows you how to download the project to your computer.

---

## Instructions

### 1. Open PowerShell

- Press the **Windows key** on your keyboard
- Type **PowerShell**
- Click on "Windows PowerShell" to open it

---

### 2. Create a Projects Folder

Copy and paste this command, then press Enter:

```bash
mkdir C:\projects
```

> 💡 If you see "folder already exists" that's fine — no problem.

Now enter that folder:

```bash
cd C:\projects
```

---

### 3. Clone the Repository

Copy and paste this command exactly:

```bash
git clone https://github.com/yaniv-dp/ecommerce-ai-recommender.git
```

Wait for it to finish. You should see something like:

```
Cloning into 'ecommerce-ai-recommender'...
remote: Enumerating objects: 5, done.
remote: Counting objects: 100% (5/5), done.
remote: Compressing objects: 100% (4/4), done.
Receiving objects: 100% (5/5), done.
```

---

### 4. Enter the Project Folder

```bash
cd ecommerce-ai-recommender
```

---

### 5. Verify It Worked

Run this command:

```bash
dir
```

You should see these files:

```
README.md
LICENSE
.gitignore
```

---

## ✅ Done Checklist

- [ ] No errors when running `git clone`
- [ ] You are inside the `ecommerce-ai-recommender` folder
- [ ] You can see `README.md` when you run `dir`

---

## Troubleshooting

### Error: "git is not recognized"

Git is not installed. Go back to [Step 1: Prerequisites](01-prerequisites-windows.md) and complete "Part 1: Install Git".

---

### Error: "Repository not found"

**Cause A: The repository is private and you don't have access**

Ask the project lead (Yaniv) to add you as a collaborator:

1. Go to: https://github.com/yaniv-dp/ecommerce-ai-recommender/settings/access
2. Click "Add people"
3. Enter team member's GitHub username

**Cause B: Typo in the URL**

Make sure you copy the exact URL:

```
https://github.com/yaniv-dp/ecommerce-ai-recommender.git
```

---

### Error: "Authentication failed" or asks for password

GitHub requires a Personal Access Token (not your password).

**How to create a token:**

1. Go to: https://github.com/settings/tokens
2. Click "Generate new token" → "Generate new token (classic)"
3. Give it a name like "my-laptop"
4. Check these permissions: ✅ **repo** (all)
5. Click "Generate token"
6. **Copy the token immediately** (you won't see it again)
7. Use this token as your password when git asks

---

### Error: "fatal: destination path already exists"

You already cloned the repo before. Just enter the folder:

```bash
cd C:\projects\ecommerce-ai-recommender
```

If you want to start fresh:

```bash
rmdir /s /q C:\projects\ecommerce-ai-recommender
git clone https://github.com/yaniv-dp/ecommerce-ai-recommender.git
```

---

## Report Back

Once complete, message the team chat:

> "Step 2 done. I'm in the project folder and can see the files."

---

## Next Step

Proceed to: [Step 3: Install Dependencies](03-install-dependencies.md)

---

**Document Version:** 1.0  
**Last Updated:** January 30, 2025
