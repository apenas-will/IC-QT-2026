OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(pi/4) q0,q1; }
qreg q[3];
creg c0[1];
creg c1[1];
creg c2[1];
u(pi/2,0,pi) q[2];
cx q[2],q[1];
cx q[0],q[1];
mcphase(pi/4) q[1],q[0];
u(pi/2,0,pi) q[0];
measure q[0] -> c0[0];
measure q[1] -> c1[0];
if (c1 == 1) u(pi,0,pi) q[2];
if (c0 == 1) u(0,0,pi) q[2];
