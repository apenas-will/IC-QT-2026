OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(pi/4) q0,q1; }
qreg q[3];
ccx q[2],q[1],q[0];
cx q[2],q[1];
mcphase(pi/4) q[1],q[2];
