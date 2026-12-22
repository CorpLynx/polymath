Objective: count the protons, neutrons and electrons in any atom or ion, and work average atomic mass problems.

## The three rules

Every counting problem in this lesson uses the same three rules from the last two lessons [[cite:openstax-chem2e @ §2.3]]:

1. **Protons** equal the atomic number: $p = Z$. Look it up on the periodic table if you're given only the symbol.
2. **Neutrons** are what's left of the mass number: $N = A - Z$.
3. **Electrons** equal the protons in a neutral atom. An ion's charge tells you how many were lost or gained: $e = Z - \text{charge}$.

The third rule trips people up, so look at the sign. A positive ion (a **cation**) has *lost* electrons, so it has fewer electrons than protons. A negative ion (an **anion**) has *gained* electrons. Losing negative charges makes an ion positive.

## Worked example 1: an atom

How many protons, neutrons and electrons are in iron-56?

- Iron's symbol is Fe and its atomic number is 26, so $p = 26$.
- $N = 56 - 26 = 30$ neutrons.
- The atom is neutral, so it has 26 electrons.

## Worked example 2: an ion

How many protons, neutrons and electrons are in $\ce{^{32}S^{2-}}$, a sulfide ion?

- Sulfur's atomic number is 16, so $p = 16$.
- $N = 32 - 16 = 16$ neutrons.
- The charge is $-2$, so $e = 16 - (-2) = 18$ electrons. The ion gained two electrons.

Check the charge: 16 protons and 18 electrons give $16 - 18 = -2$. It matches.

```check
type: shortAnswer
prompt: How many electrons does a magnesium ion, Mg²⁺, have? (Magnesium's atomic number is 12.)
answer: "10"
explanation: e = Z − charge = 12 − 2 = 10. The ion lost two electrons.
objective: chem-m1-o3
```

## Your turn

Work each exercise on paper before revealing the hints. Use the periodic table for atomic numbers.

```exercise
prompt: How many protons, neutrons and electrons are in an atom of uranium-238? Uranium's atomic number is 92.
hints:
  - Protons equal the atomic number.
  - Subtract the atomic number from the mass number to get neutrons.
  - The atom is neutral, so electrons equal protons.
solution: 92 protons, 238 − 92 = 146 neutrons and 92 electrons.
```

```exercise
prompt: How many protons, neutrons and electrons are in the aluminum ion ²⁷Al³⁺? Aluminum's atomic number is 13.
hints:
  - Start with protons from the atomic number.
  - Neutrons are 27 − 13.
  - A charge of +3 means three electrons were lost.
solution: 13 protons, 14 neutrons and 13 − 3 = 10 electrons.
```

```exercise
prompt: An ion has 17 protons, 18 neutrons and 18 electrons. Identify it and write its symbol with mass number and charge.
hints:
  - Seventeen protons tells you the element.
  - The mass number is protons plus neutrons.
  - Compare protons with electrons to get the charge.
solution: Element 17 is chlorine. The mass number is 17 + 18 = 35, and 17 − 18 = −1, so it is chloride, ³⁵Cl⁻.
```

## Average atomic mass practice

Weighted averages show up again when you calculate moles later in the course, so it's worth getting fluent now. Remember the sanity check: the answer must fall between the isotope masses, nearer the more abundant one.

```exercise
prompt: Copper is 69.15% copper-63 (62.930 amu) and 30.85% copper-65 (64.928 amu). Calculate copper's average atomic mass.
hints:
  - Convert each percentage to a decimal fraction.
  - Multiply each fraction by its isotope's mass.
  - Add the two products.
solution: 0.6915 × 62.930 + 0.3085 × 64.928 = 43.516 + 20.030 = 63.55 amu.
```

```exercise
prompt: Magnesium has three isotopes, magnesium-24 (78.99%, 23.985 amu), magnesium-25 (10.00%, 24.986 amu) and magnesium-26 (11.01%, 25.983 amu). Calculate its average atomic mass.
hints:
  - The method is the same with three isotopes. You add three products instead of two.
  - The fractions are 0.7899, 0.1000 and 0.1101.
solution: 0.7899 × 23.985 + 0.1000 × 24.986 + 0.1101 × 25.983 = 18.946 + 2.499 + 2.861 = 24.31 amu.
```

```check
type: mcq
prompt: Lithium is 7.59% lithium-6 and 92.41% lithium-7. Without calculating, which is closest to its average atomic mass?
options: ["6.1 amu", "6.5 amu", "6.9 amu", "7.4 amu"]
answer: "6.9 amu"
explanation: Lithium-7 makes up over 92% of natural lithium, so the average must be just under 7. The exact value is 6.94 amu.
objective: chem-m1-o4
```

## Common mistakes

- **Adding the charge instead of subtracting it.** For $\ce{Ca^{2+}}$, electrons are $20 - 2 = 18$, not 22.
- **Using the average atomic mass as the mass number.** The mass number is a whole number for one isotope. Chlorine's 35.45 is an average across isotopes, so no single chlorine atom has a mass number of 35.45.
- **Forgetting to convert percentages.** Multiply by 0.7576, not 75.76, or your answer will be 100 times too big.
