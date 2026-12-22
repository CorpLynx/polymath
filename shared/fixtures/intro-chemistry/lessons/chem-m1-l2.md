Objective: describe the three particles inside an atom and calculate an element's average atomic mass from its isotopes.

## Inside the atom

Every atom has two regions. At the center is the **nucleus**, which holds nearly all of the atom's mass in a space about 100,000 times smaller across than the atom itself. Around the nucleus is a cloud of **electrons** that takes up almost all of the atom's volume [[cite:openstax-chem2e @ §2.3]].

Three particles do the work:

| Particle | Charge | Mass (amu) | Where it is |
| --- | --- | --- | --- |
| Proton | +1 | 1.0073 | Nucleus |
| Neutron | 0 | 1.0087 | Nucleus |
| Electron | −1 | 0.00055 | Around the nucleus |

Masses this small are measured in **atomic mass units** (amu), where 1 amu is defined as one-twelfth of the mass of a carbon-12 atom. Protons and neutrons each weigh about 1 amu. An electron weighs about 1/1836 as much as a proton, so electrons barely count toward an atom's mass, even though they decide almost all of its chemistry.

Opposite charges attract, and that attraction between the positive nucleus and the negative electrons holds the atom together. A neutral atom has the same number of electrons as protons, so the charges cancel.

```check
type: mcq
prompt: Which particle contributes almost nothing to an atom's mass?
options: ["Proton", "Neutron", "Electron"]
answer: "Electron"
explanation: An electron's mass is about 0.00055 amu, roughly 1/1836 of a proton's.
objective: chem-m1-o2
```

## Atomic number and mass number

The number of protons in the nucleus is the **atomic number**, written $Z$. It defines the element: every atom with 6 protons is carbon, and every atom with 8 is oxygen. Change the number of protons and you have a different element.

The **mass number**, written $A$, counts all the particles in the nucleus:

$$
A = Z + N
$$

where $N$ is the number of neutrons. Chemists write both numbers next to the element's symbol, mass number on top and atomic number below: $\ce{^{12}_{6}C}$ is a carbon atom with 6 protons and $12 - 6 = 6$ neutrons. Because the symbol already tells you $Z$, the lower number is often left out, and the atom is simply called carbon-12.

## Isotopes

Atoms of the same element always have the same number of protons, but they can have different numbers of neutrons. These versions are called **isotopes**. Carbon has three natural isotopes:

- carbon-12: 6 protons, 6 neutrons
- carbon-13: 6 protons, 7 neutrons
- carbon-14: 6 protons, 8 neutrons

Isotopes of an element behave almost identically in chemical reactions, because chemistry depends on electrons, and isotopes have the same number of electrons. They differ in mass, and some, like carbon-14, are radioactive. You can build isotopes yourself, one neutron at a time, in the PhET *Isotopes and Atomic Mass* simulation [[cite:phet-isotopes]].

```check
type: shortAnswer
prompt: How many neutrons are in an atom of oxygen-18? (Oxygen's atomic number is 8.)
answer: "10"
explanation: N = A − Z = 18 − 8 = 10.
objective: chem-m1-o3
```

## Average atomic mass

The mass printed for each element on the periodic table is not the mass of any single atom. It is the **average atomic mass**: a weighted average of the masses of the element's natural isotopes, using how common each isotope is (its natural abundance) as the weight [[cite:openstax-chem2e @ §2.3]].

$$
\text{average mass} = \sum_i (\text{fractional abundance}_i \times \text{mass}_i)
$$

**Worked example: chlorine.** Natural chlorine is 75.76% chlorine-35 (mass 34.969 amu) and 24.24% chlorine-37 (mass 36.966 amu).

1. Turn each percentage into a fraction: 0.7576 and 0.2424.
2. Multiply each fraction by its isotope's mass: $0.7576 \times 34.969 = 26.49$ amu and $0.2424 \times 36.966 = 8.961$ amu.
3. Add the products: $26.49 + 8.961 = 35.45$ amu.

That matches the 35.45 on the periodic table. Notice the average sits closer to 35 than to 37, because chlorine-35 is three times as common. A quick sanity check for any of these problems: the answer must fall between the lightest and heaviest isotope masses, and closer to the more abundant one.

```check
type: mcq
prompt: Boron is 19.9% boron-10 (10.013 amu) and 80.1% boron-11 (11.009 amu). Which is its average atomic mass?
options: ["10.01 amu", "10.51 amu", "10.81 amu", "11.01 amu"]
answer: "10.81 amu"
explanation: 0.199 × 10.013 + 0.801 × 11.009 = 1.993 + 8.818 = 10.81 amu, closer to the more common boron-11.
objective: chem-m1-o4
```

## Key ideas

- Protons (+1) and neutrons (0) sit in the nucleus and weigh about 1 amu each. Electrons (−1) surround it and weigh almost nothing.
- Atomic number $Z$ counts protons and names the element. Mass number $A = Z + N$.
- Isotopes have the same $Z$ but different numbers of neutrons.
- Average atomic mass is the abundance-weighted average of an element's isotope masses.
