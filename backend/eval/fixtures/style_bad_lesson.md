---
id: l1
title: The VPC is a router you never log in to
module: m1
minutes: 20
kind: read
aws: Route tables, longest prefix match, AZ IDs
tf: for_each over a derived map
objective: Predict any next hop inside a VPC, and generate a subnet plan that never renumbers.
---
## Forget the switch

There is no broadcast domain in a VPC. An instance ARPs for its gateway or for a neighbor, and the hypervisor answers. Every packet is routed, and the "router" is a distributed function on every host. What you configure is its policy, one route table per subnet.

That gives you three rules to reason with:

- **The lookup is the one you know.** Longest prefix wins. [[cite:rtb]]
- **The table belongs to the sending subnet.** Traffic leaving a subnet uses that subnet's table. Replies use the table of the subnet they leave from. Most one-way failures in AWS come from that sentence.
- **The local route can be beaten.** Every table holds the VPC CIDR as `local`. You can add a more specific route that matches a whole subnet and point it at a NAT gateway, a network interface or a Gateway Load Balancer endpoint. [[cite:rtb]] That is how traffic between two subnets is steered through a firewall.

```quote
text: we use the most specific route that matches the traffic (longest prefix match)
source: rtb
```

Five addresses in every subnet are gone before you start: the first four and the last. [[cite:vpcug]] A /28 gives you 11 usable hosts, not 14.

## A plan with room in it

Here is the address plan this course uses for a /20. Each tier has a mask and a starting slot, and each AZ takes the next slot. Change the number of AZs and watch what moves.

```figure
name: plan
caption: The default tiers in 10.65.0.0/20. Adding an AZ fills reserved space. Nothing already deployed changes address.
```

The gaps are deliberate. Subnet CIDRs cannot be edited in place, so a change of `cidr_block` replaces the subnet and everything in it. An address plan is a promise, and the code has to keep it.

```check
prompt: A route table holds 10.65.0.0/20 → local, 10.65.12.0/24 → eni-firewall and 0.0.0.0/0 → tgw. Where does a packet for 10.65.12.40 go?
options:
  - Straight to the destination, because local routes always win
  - To the firewall interface, because /24 beats /20
  - To the transit gateway, because the default route is static
  - Nowhere, because AWS rejects a route inside the VPC CIDR
answer: 1
why: Longest prefix match applies to the local route too. The override is accepted because it covers one whole subnet.
objective: o1a
```

## Why count breaks networks

The obvious first version is a list and `count`. It works until someone removes the middle AZ. `aws_subnet.app[2]` becomes `aws_subnet.app[1]`, its CIDR no longer matches, and Terraform plans to replace a subnet that nobody touched.

`for_each` addresses each subnet by a key you choose, such as `aws_subnet.this["app/use1-az2"]`. The hard part is producing the map. You have tiers in one variable and AZs in another, and you need their product:

{{file modules/vpc/main.tf}}

Read `local.subnets` from the inside out:

1. The inner `for` turns one tier into a map with an entry per AZ. `i` is the AZ's position, so it picks the slot.
2. The outer `for` gives a list of those maps, one per tier.
3. `merge(list...)` expands the list into arguments and flattens it into one map.

`cidrsubnet(prefix, newbits, netnum)` extends the mask by `newbits` and returns the block numbered `netnum`. In a /20, `newbits = 3` means /23s, and block 1 starts at 10.65.2.0.

## The rule that decides your keys

```quote
text: must be known before Terraform performs any remote resource actions
source: foreach
```

This applies to the keys of the map, not to every value in it. [[cite:foreach]] That difference matters here. When the VPC gets its CIDR from IPAM, `aws_vpc.this.cidr_block` is unknown during the first plan, so every subnet CIDR is unknown too. The plan still works because the keys are built only from variables.

```callout
kind: tip
text: Before you write a for_each, ask where the key comes from. If the answer is an ID, a CIDR or anything else that AWS returns, pick a different key.
```

## AZ names lie

`us-east-1a` in your account may be a different building from `us-east-1a` in another account. AZ **IDs** such as `use1-az1` are the same everywhere. In a multi-account network that shares firewalls and transit gateway attachments by zone, using names can send traffic across zones without any sign of it. The module takes `availability_zone_id` for that reason.

```check
prompt: Which change to this module's inputs forces Terraform to replace existing subnets?
options:
  - Appending a fourth AZ ID to the end of az_ids
  - Adding a new tier that uses an unused slot
  - Inserting a new AZ ID at the start of az_ids
  - Raising the number of routes in a tier's table
answer: 2
why: Position in az_ids decides the slot. Inserting at the front shifts every index, so every CIDR changes. Append only.
objective: o1b
```

```exercise
prompt: Your team wants a cache tier of /25 subnets in the same /20, with room for four AZs. Choose newbits and slot without touching any existing tier.
hints:
  - A /25 in a /20 needs newbits = 5, so there are 32 slots of 128 addresses.
  - With four AZs reserved, app ends at 10.65.9.255 and data starts at 10.65.12.0.
  - 10.65.10.0 is 2,560 addresses into the block. Divide by 128.
solution: |
  `cache = { newbits = 5, slot = 20 }`

  Slot 20 starts at 20 × 128 = 2,560, which is 10.65.10.0/25. Four AZs run through slot 23 and end at 10.65.11.255, just below the data tier. The validation you meet in lesson 3 checks this for you.
```
