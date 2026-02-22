"""Shared test fixtures."""


import pytest


@pytest.fixture(autouse=True)
def aws_env(monkeypatch):
    """Set AWS environment variables for testing."""
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SECURITY_TOKEN", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")


@pytest.fixture
def sample_recipe_markdown():
    """Return a sample processed recipe markdown."""
    return """# Keto Sourdough Bread

## Description
A low-carb sourdough bread using almond flour and psyllium husk.

## Servings
12

## Prep Time / Cook Time
Prep: 15 min / Cook: 45 min

## Ingredients
- 2 cups almond flour
- 1/4 cup psyllium husk powder
- 2 tsp baking powder
- 1 tsp salt
- 4 large eggs
- 1/4 cup melted butter
- 1 cup warm water
- 1 tbsp apple cider vinegar

## Instructions
1. Preheat oven to 350°F (175°C).
2. Mix dry ingredients in a large bowl.
3. Whisk eggs, melted butter, water, and vinegar together.
4. Combine wet and dry ingredients, mix until uniform dough forms.
5. Shape into a loaf on a parchment-lined baking sheet.
6. Score the top with a knife.
7. Bake for 45 minutes until golden and hollow-sounding when tapped.
8. Cool completely before slicing.

## Nutrition (per serving)
- Calories: 145 [estimated]
- Net Carbs: 2g [estimated]
- Total Carbs: 5g [estimated]
- Fat: 12g [estimated]
- Protein: 6g [estimated]
- Fiber: 3g [estimated]

## Tags
keto, low-carb, bread, baking
"""
